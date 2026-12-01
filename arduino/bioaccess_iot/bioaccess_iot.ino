/*
 * =====================================================================
 *  BioAccess - Firmware Arduino Uno (LED RGB + LCD 16x2 I2C + Buzzer)
 * =====================================================================
 *  Conexiones fisicas exactas:
 *    - LED RGB (catodo comun, pata comun a GND con resistencias 220 ohm):
 *        Rojo  -> Pin 9
 *        Verde -> Pin 10
 *        Azul  -> Pin 11
 *        (Control digital HIGH/LOW; se evita analogWrite() porque en
 *         Arduino Uno tone() usa Timer2 y desactiva PWM en el pin 11)
 *
 *    - Buzzer (pasivo por defecto; cambiar BUZZER_ACTIVE si es activo):
 *        Senal (+) -> Pin 8
 *        GND   (-) -> GND
 *
 *    - Pantalla LCD 16x2 con modulo I2C (PCF8574):
 *        VCC -> 5V
 *        GND -> GND
 *        SDA -> A4
 *        SCL -> A5
 *        Direccion I2C por defecto: 0x27
 *        (Cambiar LCD_I2C_ADDR a 0x3F si la pantalla no muestra texto)
 *
 *  Libreria requerida en Arduino IDE:
 *    - "LiquidCrystal I2C" de Frank de Brabander (Gestor de Librerias)
 *
 *  Protocolo serial (9600 baudios, ASCII, lineas terminadas en '\n'):
 *      TIPO:MENSAJE
 *      W:<msg>  -> Espera / listo        (LED azul fijo | silencio)
 *      G:<Nom>  -> Acceso concedido      (LED verde | 2 pitidos ascendentes)
 *      A:<Nom>  -> Ya registrado         (LED celeste | 1 pitido informativo)
 *      3:       -> Verificacion 3 dedos  (LED amarillo | 1 pitido breve)
 *      D:<msg>  -> Acceso denegado       (LED rojo fijo | 1 pitido grave)
 *      F:<msg>  -> Fallo prueba de vida  (LED rojo parpadea 3x | 3 pitidos alerta)
 *      P        -> Ping healthcheck      (responde "PONG")
 *
 *  Diseno no bloqueante:
 *    - Sin delay() en loop() (temporizacion con millis()).
 *    - Buffer estatico (sin String dinamico para proteger la SRAM).
 * =====================================================================
 */

#include <Wire.h>
#include <LiquidCrystal_I2C.h>

// ------------------------- Configuracion -----------------------------
const unsigned long SERIAL_BAUDRATE = 9600UL;
const unsigned long SPOOF_BLINK_MS = 150UL;  // intervalo de parpadeo y pitidos de alerta

// Tipo de buzzer conectado al pin 8:
//   false -> buzzer pasivo (usa tone() / noTone() con distintas frecuencias)
//   true  -> buzzer activo (usa digitalWrite HIGH / LOW con los mismos tiempos)
const bool BUZZER_ACTIVE = false;

// Direccion I2C del LCD 16x2.
// IMPORTANTE: Cambia 0x27 a 0x3F si la pantalla enciende pero no
// muestra texto.
const uint8_t LCD_I2C_ADDR = 0x27;
const uint8_t LCD_COLS = 16;
const uint8_t LCD_ROWS = 2;

// Pines LED RGB (catodo comun -> GND, HIGH enciende, LOW apaga)
const uint8_t PIN_LED_R = 9;
const uint8_t PIN_LED_G = 10;
const uint8_t PIN_LED_B = 11;

// Pin del buzzer
const uint8_t BUZZER_PIN = 8;

const uint8_t RX_BUFFER_SIZE = 48;  // comando + ':' + mensaje + margen

// -------------------- Patrones de sonido -----------------------------
struct BuzzerStep {
  uint16_t freqHz;      // 0 = silencio (pausa entre pitidos)
  uint16_t durationMs;
};

// 3: Verificacion 3 dedos -> 1 pitido breve y suave
const BuzzerStep PATTERN_THREE_FINGERS[] = {
  {1000, 120}
};

// G: Acceso concedido -> 2 pitidos cortos ascendentes y alegres
const BuzzerStep PATTERN_GRANTED[] = {
  {1200, 100},
  {0, 60},
  {1800, 140}
};

// A: Ya registrado -> 1 pitido corto informativo
const BuzzerStep PATTERN_ALREADY[] = {
  {1400, 120}
};

// D: Acceso denegado -> 1 pitido grave y mas largo
const BuzzerStep PATTERN_DENIED[] = {
  {400, 350}
};

// F: Fallo de vitalidad / spoof -> 3 pitidos rapidos sincronizados con el LED rojo
const BuzzerStep PATTERN_SPOOF[] = {
  {350, 150},
  {0, 150},
  {350, 150},
  {0, 150},
  {350, 150}
};

const uint8_t PATTERN_THREE_FINGERS_LEN = sizeof(PATTERN_THREE_FINGERS) / sizeof(BuzzerStep);
const uint8_t PATTERN_GRANTED_LEN = sizeof(PATTERN_GRANTED) / sizeof(BuzzerStep);
const uint8_t PATTERN_ALREADY_LEN = sizeof(PATTERN_ALREADY) / sizeof(BuzzerStep);
const uint8_t PATTERN_DENIED_LEN = sizeof(PATTERN_DENIED) / sizeof(BuzzerStep);
const uint8_t PATTERN_SPOOF_LEN = sizeof(PATTERN_SPOOF) / sizeof(BuzzerStep);

// --------------------------- Estado ----------------------------------
enum class IoTState : uint8_t {
  WAITING,
  GRANTED,
  ALREADY_REGISTERED,
  THREE_FINGERS,
  DENIED,
  SPOOF
};

LiquidCrystal_I2C lcd(LCD_I2C_ADDR, LCD_COLS, LCD_ROWS);

char rxBuffer[RX_BUFFER_SIZE];
uint8_t rxIndex = 0;
bool rxOverflow = false;

IoTState currentState = IoTState::WAITING;
unsigned long lastBlinkAt = 0;
uint8_t spoofTogglesRemaining = 0;
bool spoofLedOn = false;

const BuzzerStep *activePattern = nullptr;
uint8_t activePatternLength = 0;
uint8_t activePatternIndex = 0;
unsigned long buzzerStepStartAt = 0;

// ----------------------- Prototipos ----------------------------------
void readSerialNonBlocking();
void processFrame(const char *frame);
void applyState(IoTState state, const char *message);
void updateAnimations(unsigned long now);
void updateBuzzer(unsigned long now);
void startBuzzerPattern(const BuzzerStep *pattern, uint8_t stepCount, unsigned long now);
void stopBuzzer();
void buzzerOn(uint16_t frequencyHz);
void buzzerOff();
void setColor(bool r, bool g, bool b);
void printLcd(const char *line1, const char *line2);

// =====================================================================
void setup() {
  pinMode(PIN_LED_R, OUTPUT);
  pinMode(PIN_LED_G, OUTPUT);
  pinMode(PIN_LED_B, OUTPUT);
  pinMode(BUZZER_PIN, OUTPUT);
  buzzerOff();

  lcd.init();
  lcd.backlight();

  Serial.begin(SERIAL_BAUDRATE);

  applyState(IoTState::WAITING, "");
  Serial.println(F("READY"));
}

void loop() {
  const unsigned long now = millis();
  readSerialNonBlocking();
  updateAnimations(now);
  updateBuzzer(now);
}

// =====================================================================
//  Lectura serial no bloqueante (linea terminada en '\n')
// =====================================================================
void readSerialNonBlocking() {
  while (Serial.available() > 0) {
    const char c = static_cast<char>(Serial.read());

    if (c == '\r') {
      continue;
    }
    if (c == '\n') {
      rxBuffer[rxIndex] = '\0';
      if (rxOverflow) {
        Serial.println(F("ERR:OVERFLOW"));
      } else if (rxIndex > 0) {
        processFrame(rxBuffer);
      }
      rxIndex = 0;
      rxOverflow = false;
      continue;
    }
    if (rxIndex < RX_BUFFER_SIZE - 1) {
      rxBuffer[rxIndex++] = c;
    } else {
      rxOverflow = true;  // descarta el resto hasta '\n'
    }
  }
}

void processFrame(const char *frame) {
  const char command = frame[0];
  const char *message = (frame[1] == ':') ? &frame[2] : "";

  switch (command) {
    case 'W':
    case 'I':  // alias compatible con versiones previas
      applyState(IoTState::WAITING, message);
      break;
    case 'G':
      applyState(IoTState::GRANTED, message);
      break;
    case 'A':
      applyState(IoTState::ALREADY_REGISTERED, message);
      break;
    case '3':
      applyState(IoTState::THREE_FINGERS, message);
      break;
    case 'D':
      applyState(IoTState::DENIED, message);
      break;
    case 'F':
      applyState(IoTState::SPOOF, message);
      break;
    case 'P':
      Serial.println(F("PONG"));
      return;
    default:
      Serial.println(F("ERR:CMD"));
      return;
  }
  Serial.print(F("ACK:"));
  Serial.println(command);
}

// =====================================================================
//  Maquina de estados (LED RGB + LCD 16x2 + Buzzer)
// =====================================================================
void applyState(IoTState state, const char *message) {
  const unsigned long now = millis();
  currentState = state;
  spoofTogglesRemaining = 0;
  stopBuzzer();

  switch (state) {
    case IoTState::WAITING:
      setColor(false, false, true);  // Azul fijo
      printLcd("BioAccess Listo", "Mire la camara");
      break;

    case IoTState::GRANTED:
      setColor(false, true, false);  // Verde
      printLcd("Bienvenido", message[0] ? message : "Acceso OK");
      startBuzzerPattern(PATTERN_GRANTED, PATTERN_GRANTED_LEN, now);
      break;

    case IoTState::ALREADY_REGISTERED:
      setColor(false, true, true);  // Celeste (Verde + Azul)
      printLcd("Ya registrado", message[0] ? message : "En sesion");
      startBuzzerPattern(PATTERN_ALREADY, PATTERN_ALREADY_LEN, now);
      break;

    case IoTState::THREE_FINGERS:
      setColor(true, true, false);  // Amarillo (Rojo + Verde)
      printLcd("Verificacion", "Muestre 3 dedos");
      startBuzzerPattern(PATTERN_THREE_FINGERS, PATTERN_THREE_FINGERS_LEN, now);
      break;

    case IoTState::DENIED:
      setColor(true, false, false);  // Rojo fijo
      printLcd("Acceso denegado", "No registrado");
      startBuzzerPattern(PATTERN_DENIED, PATTERN_DENIED_LEN, now);
      break;

    case IoTState::SPOOF:
      // Parpadea 3 veces en rojo (6 transiciones) sincronizado con 3 pitidos y termina rojo fijo
      spoofLedOn = true;
      spoofTogglesRemaining = 6;
      lastBlinkAt = now;
      setColor(true, false, false);
      printLcd("No verificado", "Acuda al docente");
      startBuzzerPattern(PATTERN_SPOOF, PATTERN_SPOOF_LEN, now);
      break;
  }
}

void updateAnimations(unsigned long now) {
  if (currentState == IoTState::SPOOF &&
      spoofTogglesRemaining > 0 &&
      now - lastBlinkAt >= SPOOF_BLINK_MS) {
    lastBlinkAt = now;
    spoofLedOn = !spoofLedOn;
    spoofTogglesRemaining--;
    setColor(spoofLedOn, false, false);
  }
}

// =====================================================================
//  Secuenciador no bloqueante de Buzzer (millis)
// =====================================================================
void startBuzzerPattern(const BuzzerStep *pattern, uint8_t stepCount, unsigned long now) {
  if (pattern == nullptr || stepCount == 0) {
    stopBuzzer();
    return;
  }
  activePattern = pattern;
  activePatternLength = stepCount;
  activePatternIndex = 0;
  buzzerStepStartAt = now;

  if (activePattern[0].freqHz > 0) {
    buzzerOn(activePattern[0].freqHz);
  } else {
    buzzerOff();
  }
}

void updateBuzzer(unsigned long now) {
  if (activePattern == nullptr) {
    return;
  }
  if (now - buzzerStepStartAt < activePattern[activePatternIndex].durationMs) {
    return;
  }

  activePatternIndex++;
  if (activePatternIndex >= activePatternLength) {
    stopBuzzer();
    return;
  }

  buzzerStepStartAt = now;
  if (activePattern[activePatternIndex].freqHz > 0) {
    buzzerOn(activePattern[activePatternIndex].freqHz);
  } else {
    buzzerOff();
  }
}

void stopBuzzer() {
  activePattern = nullptr;
  activePatternLength = 0;
  activePatternIndex = 0;
  buzzerOff();
}

void buzzerOn(uint16_t frequencyHz) {
  if (BUZZER_ACTIVE) {
    digitalWrite(BUZZER_PIN, HIGH);
  } else if (frequencyHz > 0) {
    tone(BUZZER_PIN, frequencyHz);
  } else {
    noTone(BUZZER_PIN);
    digitalWrite(BUZZER_PIN, LOW);
  }
}

void buzzerOff() {
  if (BUZZER_ACTIVE) {
    digitalWrite(BUZZER_PIN, LOW);
  } else {
    noTone(BUZZER_PIN);
    digitalWrite(BUZZER_PIN, LOW);
  }
}

// =====================================================================
//  Actuadores
// =====================================================================
void setColor(bool r, bool g, bool b) {
  // Catodo comun (GND): HIGH enciende, LOW apaga.
  // Se usa digitalWrite() en los 3 pines para evitar conflicto de Timer2
  // con tone(), que deshabilita analogWrite() en el pin 11 (canal azul).
  digitalWrite(PIN_LED_R, r ? HIGH : LOW);
  digitalWrite(PIN_LED_G, g ? HIGH : LOW);
  digitalWrite(PIN_LED_B, b ? HIGH : LOW);
}

void printLcd(const char *line1, const char *line2) {
  char row[LCD_COLS + 1];

  lcd.setCursor(0, 0);
  snprintf(row, sizeof(row), "%-16.16s", line1);
  lcd.print(row);

  lcd.setCursor(0, 1);
  snprintf(row, sizeof(row), "%-16.16s", line2);
  lcd.print(row);
}
