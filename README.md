# BioAccess — Sistema Inteligente de Control de Acceso y Asistencia

Sistema de control de acceso con **reconocimiento facial (Face-ID)**, **antispoofing**
(parpadeo / gesto de 3 dedos) e **IoT** (Arduino Uno + LED RGB + LCD 16x2), ejecutado
100 % en **CPU** (Edge Computing). Especificación completa: [`docs/SPEC.md`](docs/SPEC.md).

> **Estado:** Iteración 1 — *scaffolding* arquitectónico. La lógica pesada de ML
> (Face Mesh, Hands, encoder de embeddings) y el dashboard completo están marcados
> con `TODO(iteracion-N)`.

---

## 1. Arquitectura

```mermaid
flowchart LR
    CAM["Cámara"] --> VP["VisionPipeline<br/>(Strategy)"]
    VP --> POL["AccessDecisionPolicy"]
    POL --> BUS["EventBus<br/>(Observer)"]
    BUS -- SYNC --> ARD["ArduinoObserver"] --> SER["SerialController<br/>(Singleton)"] --> UNO["Arduino Uno<br/>LED + LCD"]
    BUS -- ASYNC --> MON["MongoAccessLogObserver"] --> DB["MongoConnection<br/>(Singleton)"]
    API["FastAPI"] --> DB
    WEB["Dashboard web"] --> API
```

| Patrón | Dónde | Propósito |
|---|---|---|
| **Singleton** | `src/core/singleton.py` → `SerialController`, `MongoConnection` | Un único puerto COM y un único pool de MongoDB por proceso (thread-safe). |
| **Strategy** | `src/vision/interfaces.py`, `detectors/`, `liveness/`, `pipeline.py` | Intercambiar Haar / MediaPipe y parpadeo / 3 dedos sin tocar el pipeline. |
| **Observer** | `src/core/event_bus.py`, `subscribers.py` | Desacoplar “rostro validado/rechazado” de Arduino (síncrono) y MongoDB (asíncrono, no bloquea FPS). |
| Repository / Factory | `src/database/repositories/`, `src/vision/registry.py` | Acceso a datos encapsulado y creación de estrategias por nombre (OCP). |

### Estructura

```text
BioAccess/
├── arduino/bioaccess_controller/   # Sketch .ino (serial no bloqueante con millis())
├── docs/SPEC.md                    # Especificación
├── frontend/                       # Dashboard web (servido en /dashboard)
├── src/
│   ├── api/                        # FastAPI: health, usuarios/enrolamiento, auditoría
│   ├── core/                       # Singleton, eventos, EventBus, motor y suscriptores
│   ├── database/                   # MongoConnection + repositorios
│   ├── iot/                        # Protocolo serial, transportes (real/mock), controlador
│   ├── vision/                     # Interfaces Strategy, detectores, vitalidad, matcher
│   ├── config.py                   # Configuración desde .env
│   └── main.py                     # Punto de entrada del motor
└── tests/                          # pytest (sin hardware ni MongoDB real)
```

---

## 2. Requisitos previos

- **Python 3.10 – 3.12** (recomendado 3.11). MediaPipe aún no garantiza ruedas para
  versiones más nuevas; en 3.13+ el resto del proyecto funciona, pero `mediapipe` se omite.
- **MongoDB Community** local (o Docker: `docker run -d -p 27017:27017 mongo:7`).
  *Opcional* para la iteración 1: las pruebas usan `mongomock`.
- **Arduino IDE 2.x** (solo si vas a usar el hardware real).

---

## 3. Levantar el entorno virtual (venv)

### Windows (PowerShell)

```powershell
cd "BioAccess - Sistema Inteligente"
py -3.11 -m venv .venv            # o: python -m venv .venv
.\.venv\Scripts\Activate.ps1
# Si PowerShell bloquea el script:
#   Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

### Linux / macOS

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
```

> En Linux, para acceder al puerto serial: `sudo usermod -aG dialout $USER` (y reiniciar sesión).

---

## 4. Ejecutar

| Acción | Comando |
|---|---|
| Pruebas unitarias | `pytest` |
| Linter PEP-8 | `flake8 src tests` |
| Demo extremo a extremo **sin cámara ni Arduino** | `python -m src.main --simulate --no-db` |
| Demo guardando en MongoDB | `python -m src.main --simulate` |
| API + dashboard | `uvicorn src.api.main:app --reload` → http://127.0.0.1:8000/docs y `/dashboard` |
| Motor con cámara (iteración 2) | `python -m src.main` |

### Usar el Arduino real

1. Abrir `arduino/bioaccess_controller/bioaccess_controller.ino` en Arduino IDE y subirlo.
2. Identificar el puerto (Herramientas → Puerto, p. ej. `COM4`).
3. **Cerrar el Monitor Serial** del IDE (si no, el puerto queda ocupado).
4. En `.env`: `SERIAL_MOCK=false` y `SERIAL_PORT=COM4`.
5. `python -m src.main --simulate --no-db` → el LED debe pasar por azul, verde, rojo y rojo parpadeante.

### Protocolo serial (9600 baudios)

Trama ASCII: `<CMD>[:<mensaje ≤16 caracteres>]\n`

| CMD | Estado | LED | LCD fila 1 |
|---|---|---|---|
| `I` | Espera / escaneando | Azul (respiración) | `BioAccess` |
| `G` | Acceso permitido | Verde | `ACCESO PERMITIDO` |
| `D` | Acceso denegado | Rojo | `ACCESO DENEGADO` |
| `F` | Fraude detectado | Rojo parpadeante | `!! ALERTA !!` |
| `P` | Ping | — | Responde `PONG` |

Tras 3 s (`millis()`), el Arduino vuelve solo al estado `I`.

---

## 5. Hoja de ruta

- **Iteración 2:** MediaPipe Face Detection/Face Mesh/Hands, encoder de embeddings ligero,
  normalización de iluminación (CLAHE) y alineación facial; carga de la galería desde MongoDB.
- **Iteración 3:** dashboard (enrolamiento con captura por webcam + auditoría en tiempo real).
- **Iteración 4:** Golden Dataset (5 integrantes + ataques) y calibración de umbrales
  (latencia < 1 s, antispoofing > 70 %, minimizar falsos positivos).

## 6. Convenciones

- PEP-8 (líneas ≤ 79), type hints en todo el código y `flake8` limpio.
- Dependencias pesadas (`cv2`, `mediapipe`, `serial`) se importan de forma diferida para que
  las pruebas corran sin cámara ni hardware.
- **Privacidad:** se guardan embeddings, nunca fotos crudas. Los datasets están en `.gitignore`.
