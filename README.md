# BioAccess — Sistema Inteligente de Control de Acceso y Asistencia

Sistema inteligente de control de acceso y registro de asistencia con **reconocimiento facial (Face-ID)**, **prueba de vida en 2 pasos (antispoofing)**, **dashboard web con video en vivo** e **integración IoT física con Arduino Uno**, ejecutado 100 % en **CPU** (Edge Computing).

Especificación del proyecto: [`docs/SPEC.md`](docs/SPEC.md).

---

## 1. Características principales (Iteraciones 1–4)

- **Reconocimiento facial en CPU:** Detección y alineación facial con **MediaPipe** (o Haar Cascades como estrategia alternativa) y extracción de embeddings vectoriales con **SFace** (OpenCV), comparados por similitud coseno. Por privacidad se almacenan embeddings en MongoDB, nunca fotos crudas.
- **Prueba de vida en 2 pasos (`blink_then_fingers`):** Primero verifica parpadeo natural (*Eye Aspect Ratio* con MediaPipe Face Mesh). Si no se detecta a tiempo o hay ambigüedad, escala automáticamente a verificación adicional mediante el gesto de **3 dedos** (MediaPipe Hands).
- **Sesiones de clase con deduplicación:** Soporte para sesiones universitarias (**Semana 1–16** + **Teoría / Práctica**), garantizando **registro único por estudiante** en cada sesión (si vuelve a pasar, se muestra como *Ya registrado* sin duplicar en MongoDB).
- **Dashboard web institucional:** Servido por FastAPI en `/dashboard` con streaming de video en vivo (**MJPEG**), HUD interactivo, enrolamiento de estudiantes, filtro de auditoría por sesión y botón de paso rápido al siguiente estudiante.
- **Integración IoT real + fallback automático:** Control físico de LED RGB, pantalla LCD 16x2 I2C y buzzer vía USB Serial (`COM8`, `9600` baudios) con sincronización en vivo de todos los estados. Si el Arduino no está conectado o el puerto falla, registra un *warning* y cae automáticamente a modo simulado (`MockSerialTransport`) para que la cámara y el dashboard nunca se detengan.

---

## 2. Arquitectura, patrones y stack

```mermaid
flowchart LR
    CAM["Cámara"] --> VP["VisionPipeline<br/>(Strategy)"]
    VP --> ENG["AccessEngine<br/>(Sesiones + HUD)"]
    ENG --> BUS["EventBus<br/>(Observer)"]
    BUS -- SYNC --> ARD["ArduinoObserver"] --> SER["SerialController<br/>(Singleton)"] --> UNO["Arduino Uno<br/>LED RGB + LCD I2C + Buzzer"]
    BUS -- ASYNC --> MON["MongoAccessLogObserver"] --> DB["MongoConnection<br/>(Singleton)"]
    API["FastAPI + MJPEG"] --> ENG
    API --> DB
    WEB["Dashboard Web"] --> API
```

### Patrones de diseño aplicados

| Patrón | Ubicación | Propósito |
|---|---|---|
| **Singleton** | `src/core/singleton.py` → `SerialController`, `MongoConnection`, `ScannerService` | Garantiza un único dueño del puerto COM, un único pool de MongoDB y una sola instancia de webcam por proceso (thread-safe). |
| **Strategy** | `src/vision/interfaces.py`, `detectors/`, `liveness/`, `encoders/`, `pipeline.py` | Permite intercambiar detectores (`mediapipe` / `haar`), vitalidad (`blink` / `three_fingers` / `blink_then_fingers`) y métricas sin modificar el pipeline. |
| **Observer** | `src/core/event_bus.py`, `src/core/subscribers.py` | Desacopla los eventos de acceso de sus suscriptores: respuesta **síncrona** hacia Arduino (< 1 s) y persistencia **asíncrona** hacia MongoDB sin frenar los FPS. |
| **Repository / Factory** | `src/database/repositories/`, `src/vision/registry.py` | Encapsula consultas a MongoDB e instancia estrategias por nombre respetando OCP y DIP. |

### Stack tecnológico

- **Backend y visión:** Python 3.10–3.12, OpenCV (`opencv-contrib-python` + SFace), MediaPipe, NumPy.
- **API y dashboard:** FastAPI, Uvicorn, streaming MJPEG, HTML/CSS/JS institucional (`frontend/`).
- **Base de datos:** MongoDB ejecutado en Docker (contenedor `mongo-dsi`) con `pymongo` (`mongomock` para pruebas).
- **Hardware embebido:** Arduino Uno, `pyserial`, LED RGB cátodo común, LCD 16x2 I2C (`LiquidCrystal_I2C`) y buzzer.

### Estructura del proyecto

```text
BioAccess - Sistema Inteligente/
├── arduino/bioaccess_iot/          # Firmware Arduino Uno (LED RGB + LCD 16x2 I2C + Buzzer)
├── docs/SPEC.md                    # Especificación funcional y técnica
├── frontend/                       # Dashboard web institucional (/dashboard)
├── scripts/
│   ├── download_models.py          # Descarga modelos locales (SFace / MediaPipe)
│   └── test_arduino.py             # Prueba rápida de hardware sin cámara
├── src/
│   ├── api/                        # FastAPI, ScannerService (MJPEG) y endpoints REST
│   ├── core/                       # Singleton, eventos, EventBus, AccessEngine y observers
│   ├── database/                   # MongoConnection y repositorios (usuarios y logs)
│   ├── iot/                        # Protocolo serial, transportes (real/mock) y controlador
│   ├── ui/                         # HUD de vista previa y captura de enrolamiento
│   ├── vision/                     # Estrategias (detección, vitalidad, SFace, matcher)
│   ├── config.py                   # Configuración centralizada desde .env
│   └── main.py                     # CLI del motor (cámara, simulación, enrolamiento)
├── tests/                          # Suite pytest (100 % sin hardware ni MongoDB real)
├── iniciar_bioaccess.bat           # Arranque en un clic (Docker + Uvicorn + navegador)
└── requirements.txt
```

---

## 3. Conexiones de hardware (Arduino Uno)

### Pinout físico

| Componente | Pin del módulo | Pin Arduino Uno | Notas |
|---|---|---|---|
| **LED RGB (cátodo común)** | Cátodo común (`-`) | `GND` | Usar resistencias de 220 Ω en R, G y B (`HIGH` enciende, `LOW` apaga). |
| **LED RGB** | Rojo (`R`) | `Pin 9` | Canal rojo (control digital `digitalWrite`). |
| **LED RGB** | Verde (`G`) | `Pin 10` | Canal verde (control digital `digitalWrite`). |
| **LED RGB** | Azul (`B`) | `Pin 11` | Canal azul (control digital `digitalWrite` para evitar conflicto de Timer2 con `tone()`). |
| **Buzzer** | Señal (`+`) | `Pin 8` | Pasivo por defecto (`BUZZER_ACTIVE = false`); cambiar a `true` en el sketch si es activo. |
| **Buzzer** | Tierra (`-`) | `GND` | Tierra común. |
| **LCD 16x2 I2C** | `VCC` | `5V` | Alimentación del módulo PCF8574. |
| **LCD 16x2 I2C** | `GND` | `GND` | Tierra común. |
| **LCD 16x2 I2C** | `SDA` | `A4` | Datos I2C. |
| **LCD 16x2 I2C** | `SCL` | `A5` | Reloj I2C. Dirección por defecto: **`0x27`** (cambiar a `0x3F` en el sketch si no muestra texto). |

### Protocolo serial (`9600` baudios)

Trama ASCII normalizada (sin tildes ni `ñ`) terminada en `\n`: `TIPO:MENSAJE`.

| Comando | Estado | Color LED RGB | Sonido (Buzzer Pin 8) | LCD Línea 1 | LCD Línea 2 |
|---|---|---|---|---|---|
| `W:` | Espera / listo | Azul fijo | Silencio | `BioAccess Listo` | `Mire la camara` |
| `3:` | Verificación adicional | Amarillo (Rojo + Verde) | 1 pitido breve (120 ms, 1000 Hz) | `Verificacion` | `Muestre 3 dedos` |
| `G:<Nombre>` | Acceso concedido | Verde | 2 pitidos ascendentes (100 ms @ 1200 Hz + 140 ms @ 1800 Hz) | `Bienvenido` | `<Nombre>` (máx. 16 chars) |
| `A:<Nombre>` | Ya registrado en sesión | Celeste (Verde + Azul) | 1 pitido corto informativo (120 ms, 1400 Hz) | `Ya registrado` | `<Nombre>` (máx. 16 chars) |
| `D:<Motivo>` | Acceso denegado | Rojo fijo | 1 pitido grave largo (350 ms, 400 Hz) | `Acceso denegado` | `No registrado` |
| `F:<Motivo>` | Falló prueba de vida / spoof | Rojo parpadeando 3x y fijo | 3 pitidos rápidos de alerta (150 ms @ 350 Hz, sincronizados con el LED) | `No verificado` | `Acuda al docente` |
| `P` | Healthcheck (*ping*) | *(sin cambio)* | *(sin cambio)* | *(sin cambio)* | Responde `PONG` |

---

## 4. Guía rápida de ejecución

### Preparación inicial (una sola vez)

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Asegúrate de tener en `.env` el puerto de tu Arduino (por defecto `SERIAL_PORT=COM8`, `SERIAL_BAUDRATE=9600`, `SERIAL_MOCK=false`) y el contenedor de MongoDB creado en Docker (`docker run -d --name mongo-dsi -p 27017:27017 mongo:7`).

### 1) Subir el firmware al Arduino Uno

1. Abre [`arduino/bioaccess_iot/bioaccess_iot.ino`](arduino/bioaccess_iot/bioaccess_iot.ino) en **Arduino IDE**.
2. Instala la librería **LiquidCrystal I2C** (de Frank de Brabander) desde el Gestor de Librerías.
3. Selecciona la placa **Arduino Uno** y el puerto **`COM8`** (o el puerto asignado en tu PC).
4. Sube el sketch y **cierra el Monitor Serial** antes de usar Python (para no bloquear el puerto COM).

### 2) Probar el hardware sin abrir la cámara

```powershell
.\.venv\Scripts\python.exe scripts/test_arduino.py
```

El script espera ~2 s al reinicio DTR del Arduino Uno y recorre automáticamente todos los estados (`W:`, `3:`, `G:Angel`, `A:Angel`, `D:No registrado`, `F:Alerta` y vuelta a `W:`) con 2.5 s entre cada uno.

### 3) Arrancar BioAccess en un clic

Haz doble clic en [`iniciar_bioaccess.bat`](iniciar_bioaccess.bat) (o ejecútalo desde terminal). El script:

1. Enciende el contenedor de MongoDB (`mongo-dsi`) en Docker.
2. Activa `.venv` y abre automáticamente `http://127.0.0.1:8000/dashboard/` en el navegador.
3. Inicia el servidor FastAPI con Uvicorn en `http://127.0.0.1:8000` (documentación API en `/docs`).

> Si el Arduino no está conectado al iniciar el escáner, el sistema cambia automáticamente a transporte simulado (`MockSerialTransport`) sin bloquear la cámara ni el dashboard.

### 4) Pruebas unitarias y linter PEP-8

```powershell
.\.venv\Scripts\pytest.exe
.\.venv\Scripts\flake8.exe src tests scripts/test_arduino.py
```

Las pruebas usan `MockSerialTransport` y `mongomock`, por lo que se ejecutan sin depender de cámara, puerto COM físico ni servidor MongoDB.
