# SPEC.md - BioAccess: Sistema Inteligente de Control de Acceso y Asistencia

## 1. Visión y Contexto del Proyecto
**BioAccess** es un sistema inteligente de control de acceso y registro de asistencia automatizado con reconocimiento biométrico facial (Face-ID), detección de vitalidad (antispoofing) y hardware embebido.
- **Enfoque:** Edge Computing local (sin depender de nube para la inferencia crítica) y presupuesto S/. 0.
- **Hardware disponible:** Laptop estándar con cámara web integrada (ejecución en CPU, sin GPU dedicada) o cámara web, si es que el usuario la tuviese, Arduino Uno conectado vía USB Serial, protoboard, LED RGB y Display LCD 16x2.
- **Metodología:** Lean R&D + PerSpecML + Código Limpio (PEP-8, SOLID, Patrones GoF).

## 2. Actores y Flujos Principales (User Journeys)
1. **Jornada de Matrícula (Administrador):**
   - Ingresa al dashboard web administrativo.
   - Registra los datos del estudiante y sube o captura su fotografía frontal.
   - El sistema procesa la imagen, detecta/alinea el rostro, extrae los embeddings vectoriales y los guarda en MongoDB (priorizando guardar vectores matemáticos en lugar de fotos crudas por privacidad).
2. **Jornada de Acceso (Estudiante / Seguridad):**
   - El estudiante se para frente a la cámara de la laptop.
   - El motor en Python captura frames en tiempo real, extrae características, compara contra los embeddings en MongoDB y valida vitalidad (parpadeo o gesto de 3 dedos si hay ambigüedad).
   - Si es válido: Python envía un byte de estado por puerto serial USB al Arduino Uno -> LED verde + saludo en LCD 16x2 + registro asíncrono del log de asistencia en MongoDB.
   - Si falla o detecta fraude (foto/video): Python envía señal de rechazo -> LED rojo + mensaje de error/denegado en LCD + alerta registrada en MongoDB.

## 3. Requisitos Funcionales y Criterios de Aceptación (BDD)

### US-01: Pipeline de Visión y Antispoofing
- **Historia:** Como estudiante, quiero que el sistema valide mi identidad y vitalidad usando visión artificial en el edge, para evitar demoras y suplantación de identidad.
- **BDD Escenario 1 (Éxito):** Dado que un estudiante matriculado se sitúa frente a la cámara, cuando el algoritmo detecta el rostro (Haar Cascades / HOG / MediaPipe) y aprueba los umbrales matemáticos de vitalidad, entonces el sistema autoriza el evento y envía la señal al módulo IoT.
- **BDD Escenario 2 (Bloqueo por fraude):** Dado que una persona intenta ingresar mostrando una foto impresa o video en un celular, cuando el cálculo de umbrales no detecta vitalidad real, entonces el sistema bloquea el acceso y genera una alerta de suplantación.

### US-02: Integración Edge-IoT (Arduino Uno)
- **Historia:** Como usuario (estudiante/seguridad), quiero interactuar con un Arduino Uno que gestione actuadores físicos (LED RGB y Display LCD 16x2), para recibir confirmación visual inmediata.
- **BDD Escenario 1 (Permitido):** Dado que Python aprobó la identidad, cuando se envía la señal vía Serial USB de baja latencia, entonces el Arduino enciende el LED verde y muestra un saludo en el LCD.
- **BDD Escenario 2 (Denegado):** Dado que falló la validación o vitalidad, cuando el Arduino recibe la señal de rechazo vía USB, entonces enciende el LED rojo y muestra acceso denegado en el LCD.
- **Estados del LED RGB:** Azul (espera/escaneando), Verde (aprobado), Rojo (denegado/fraude).

### US-03: Plataforma Web y Persistencia (MongoDB)
- **Historia:** Como administrador, quiero acceder a un dashboard web conectado a MongoDB, para gestionar el CRUD de usuarios y revisar la auditoría de eventos de acceso.
- **BDD Escenario 1 (Enrolamiento):** Dado que el administrador está en el dashboard, cuando registra datos y foto de un estudiante, entonces el sistema genera los vectores faciales y los almacena en MongoDB.
- **BDD Escenario 2 (Auditoría):** Dado que el sistema registra accesos, cuando el administrador entra al módulo de auditoría, entonces visualiza en tiempo real marcas de tiempo, identidades validadas y eventos denegados.

## 4. Especificación Técnica (PerSpecML)
- **Métricas Objetivo:**
  - Latencia total (captura de frame hasta encendido del LED): **< 1000 ms (1 segundo)**.
  - Precisión biométrica (Accuracy): **>= 99.99%** en usuarios enrolados.
  - Efectividad Antispoofing: **> 70%** de rechazo ante fotos/videos.
  - Trade-off clave: **Minimizar Falsos Positivos** (evitar acceso a impostores) manteniendo baja latencia en CPU.
- **Algoritmos y Librerías:**
  - Python 3.10+, OpenCV (`cv2`), MediaPipe, NumPy, `pyserial`, `pymongo` (o `motor` si es asíncrono).
  - Modelos ligeros preentrenados (Haar Cascades / HOG / MediaPipe Face Mesh & Hands para parpadeo y gesto de 3 dedos). Cálculo de similitud mediante distancia euclidiana o coseno.
- **Arquitectura de Ejecución:**
  - **Síncrona (Tiempo Real):** Cámara -> Motor Python -> Serial USB -> Arduino Uno (LED/LCD).
  - **Asíncrona (No bloqueante):** Motor Python -> MongoDB (para no congelar los FPS de la cámara) <-> Backend API + Dashboard Web.
- **Datos y Privacidad:**
  - Normalización de iluminación y recorte facial (face alignment) antes de extraer embeddings.
  - Almacenar embeddings vectoriales en MongoDB en lugar de fotos crudas cuando sea posible.
  - Golden Dataset de pruebas: 5 integrantes en distintas luces/ángulos + ataques simulados con fotos/celulares.

## 5. Diseño de Software, SOLID y Patrones GoF
Todo el código Python debe seguir **PEP-8** y **Clean Code**:
- **SRP (Responsabilidad Única):** Separar captura de video, detección/antispoofing, comunicación serial y acceso a MongoDB en módulos distintos.
- **OCP y DIP:** Programar contra clases abstractas (`abc.ABC`) para los algoritmos de visión y vitalidad.
- **Patrones obligatorios:**
  1. **Singleton:** Para la conexión Serial USB con el Arduino Uno (evitar bloqueo del puerto COM) y para la conexión a MongoDB.
  2. **Strategy:** Para intercambiar dinámicamente algoritmos de detección facial (Haar Cascades, HOG, MediaPipe) y estrategias de vitalidad (parpadeo, gesto de 3 dedos).
  3. **Observer:** Para desacoplar el evento de "rostro validado/rechazado" de sus suscriptores (el controlador de Arduino y el logger asíncrono de MongoDB).

## 6. Control de Calidad y Testing
- Linters: `flake8` o `pylint` bajo estándar PEP-8.
- Pruebas unitarias e integración: `pytest` (validación de umbrales matemáticos, formateo de bytes seriales y CRUD en MongoDB).
- No bloquear el loop principal del Arduino usando `delay()` largos; usar temporización no bloqueante (`millis()`).