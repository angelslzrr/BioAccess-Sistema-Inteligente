"""CRUD de usuarios y enrolamiento biometrico (US-03, Escenario 1)."""

from __future__ import annotations

from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from fastapi.concurrency import run_in_threadpool
from pymongo.errors import DuplicateKeyError

from src.api.dependencies import (
    get_enrollment_service,
    get_scanner,
    get_user_repository,
)
from src.api.enrollment import EnrollmentError, EnrollmentService
from src.api.scanner_service import ScannerService
from src.api.schemas import EnrollmentResponse, UserOut
from src.database.repositories.user_repository import UserRepository
from src.vision.mediapipe_runtime import ModelNotFoundError

router = APIRouter(prefix="/api/users", tags=["users"])

UserRepo = Annotated[UserRepository, Depends(get_user_repository)]
Enroller = Annotated[EnrollmentService, Depends(get_enrollment_service)]
Scanner = Annotated[ScannerService, Depends(get_scanner)]

ALLOWED_IMAGE_TYPES: frozenset[str] = frozenset({"image/jpeg", "image/png"})
MAX_IMAGE_BYTES: int = 5 * 1024 * 1024


@router.get("", response_model=list[UserOut])
def list_users(
    repo: UserRepo,
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[dict[str, object]]:
    return repo.list_users(skip=skip, limit=limit)


@router.get("/{user_id}", response_model=UserOut)
def get_user(user_id: str, repo: UserRepo) -> dict[str, object]:
    user = repo.find_by_id(user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuario no existe")
    return user


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    user_id: str, repo: UserRepo, scanner: Scanner
) -> None:
    if not repo.delete_by_id(user_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuario no existe")
    scanner.reload_gallery()


@router.post(
    "/enroll",
    response_model=EnrollmentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def enroll_user(
    repo: UserRepo,
    service: Enroller,
    scanner: Scanner,
    student_code: Annotated[str, Form(min_length=3, max_length=20)],
    full_name: Annotated[str, Form(min_length=3, max_length=80)],
    photo: Annotated[UploadFile, File(description="Foto frontal")],
    email: Annotated[str | None, Form()] = None,
) -> EnrollmentResponse:
    """Enrola al estudiante con el pipeline real de vision.

    Decodifica la foto, detecta y alinea el rostro, extrae el embedding
    SFace y lo guarda en MongoDB. La foto cruda NO se persiste.
    """
    if photo.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Use JPEG o PNG"
        )
    image_bytes = await photo.read()
    if not image_bytes or len(image_bytes) > MAX_IMAGE_BYTES:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Imagen invalida"
        )
    if repo.find_by_student_code(student_code) is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Codigo de estudiante ya registrado"
        )
    try:
        embedding = await run_in_threadpool(
            service.extract_embedding, image_bytes
        )
    except EnrollmentError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)
        ) from exc
    except ModelNotFoundError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)
        ) from exc
    try:
        user_id = repo.create(
            student_code,
            full_name.strip(),
            email=email,
            embeddings=[embedding.tolist()],
        )
    except DuplicateKeyError as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Codigo de estudiante ya registrado"
        ) from exc
    await run_in_threadpool(scanner.reload_gallery)
    return EnrollmentResponse(
        user_id=user_id,
        embeddings_stored=1,
        message="Estudiante matriculado con su vector facial.",
    )
