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
from pymongo.errors import DuplicateKeyError

from src.api.dependencies import get_user_repository
from src.api.schemas import EnrollmentResponse, UserOut
from src.database.repositories.user_repository import UserRepository

router = APIRouter(prefix="/api/users", tags=["users"])

UserRepo = Annotated[UserRepository, Depends(get_user_repository)]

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
def delete_user(user_id: str, repo: UserRepo) -> None:
    if not repo.delete_by_id(user_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuario no existe")


@router.post(
    "/enroll",
    response_model=EnrollmentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def enroll_user(
    repo: UserRepo,
    student_code: Annotated[str, Form(min_length=3, max_length=20)],
    full_name: Annotated[str, Form(min_length=3, max_length=80)],
    photo: Annotated[UploadFile, File(description="Foto frontal")],
    email: Annotated[str | None, Form()] = None,
) -> EnrollmentResponse:
    """Registra al estudiante y (en la iteracion 2) su embedding.

    TODO(iteracion-2): decodificar la imagen con ``cv2.imdecode``,
    detectar/alinear el rostro, extraer el embedding con el
    ``FaceEncoderStrategy`` y guardarlo. La foto cruda NO se persiste.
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
    try:
        user_id = repo.create(student_code, full_name, email=email)
    except DuplicateKeyError as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Codigo de estudiante ya registrado"
        ) from exc

    return EnrollmentResponse(
        user_id=user_id,
        embeddings_stored=0,
        message="Usuario creado. Extraccion de embeddings pendiente.",
    )
