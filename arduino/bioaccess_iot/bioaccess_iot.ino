/*
 * =====================================================================
 *  BioAccess - Firmware Arduino Uno (LED RGB + LCD 16x2 I2C)
 * =====================================================================
 *  Conexiones fisicas exactas:
 *    - LED RGB (catodo comun, pata comun a GND con resistencias 220 ohm):
 *        Rojo  -> Pin 9  (PWM)
 *        Verde -> Pin 10 (PWM)
 *        Azul  -> Pin 11 (PWM)
 *        (HIGH / 255 enciende, LOW / 0 apaga)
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
 *      W:<msg>  -> Espera / listo        (LED azul suave fijo)
 *      G:<Nom>  -> Acceso concedido      (LED verde)
 *      A:<Nom>  -> Ya registrado         (LED celeste: Verde + Azul)
 *      3:       -> Verificacion 3 dedos  (LED amarillo: Rojo + Verde)
 *      D:<msg>  -> Acceso denegado       (LED rojo fijo)
 *      F:<msg>  -> Fallo prueba de vida  (LED rojo parpadea 3x y fijo)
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
const unsigned long SPOOF_BLINK_MS = 200UL;  // intervalo de parpadeo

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

// Intensidad azul suave en modo espera (0-255)
const uint8_t WAITING_BLUE_LEVEL = 80;

const uint8_t RX_BUFFER_SIZE = 48;  // comando + ':' + mensaje + margen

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

// ----------------------- Prototipos ----------------------------------
void readSerialNonBlocking();
void processFrame(const char *frame);
void applyState(IoTState state, const char *message);
void updateAnimations(unsigned long now);
void setColor(uint8_t r, uint8_t g, uint8_t b);
void printLcd(const char *line1, const char *line2);

// =====================================================================
void setup() {
  pinMode(PIN_LED_R, OUTPUT);
  pinMode(PIN_LED_G, OUTPUT);
  pinMode(PIN_LED_B, OUTPUT);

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
//  Maquina de estados (LED RGB + LCD 16x2)
// =====================================================================
void applyState(IoTState state, const char *message) {
  currentState = state;
  spoofTogglesRemaining = 0;

  switch (state) {
    case IoTState::WAITING:
      setColor(0, 0, WAITING_BLUE_LEVEL);  // Azul suave fijo
      printLcd("BioAccess Listo", "Mire la camara");
      break;

    case IoTState::GRANTED:
      setColor(0, 255, 0);  // Verde
      printLcd("Bienvenido", message[0] ? message : "Acceso OK");
      break;

    case IoTState::ALREADY_REGISTERED:
      setColor(0, 255, 255);  // Celeste (Verde + Azul)
      printLcd("Ya registrado", message[0] ? message : "En sesion");
      break;

    case IoTState::THREE_FINGERS:
      setColor(255, 255, 0);  // Amarillo (Rojo + Verde)
      printLcd("Verificacion", "Muestre 3 dedos");
      break;

    case IoTState::DENIED:
      setColor(255, 0, 0);  // Rojo fijo
      printLcd("Acceso denegado", "No registrado");
      break;

    case IoTState::SPOOF:
      // Parpadea 3 veces en rojo (6 transiciones) y termina rojo fijo
      spoofLedOn = true;
      spoofTogglesRemaining = 6;
      lastBlinkAt = millis();
      setColor(255, 0, 0);
      printLcd("No verificado", "Acuda al docente");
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
    setColor(spoofLedOn ? 255 : 0, 0, 0);
  }
}

// =====================================================================
//  Actuadores
// =====================================================================
void setColor(uint8_t r, uint8_t g, uint8_t b) {
  // Catodo comun (GND): 255 = HIGH (encendido), 0 = LOW (apagado)
  analogWrite(PIN_LED_R, r);
  analogWrite(PIN_LED_G, g);
  analogWrite(PIN_LED_B, b);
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
