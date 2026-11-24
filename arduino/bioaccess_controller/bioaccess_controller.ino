/*
 * =====================================================================
 *  BioAccess - Controlador Arduino Uno (LED RGB + LCD 16x2)
 * =====================================================================
 *  Protocolo serial (9600 baudios, ASCII, terminado en '\n'):
 *
 *      <CMD>[:<MENSAJE max 16 chars>]\n
 *
 *      I  -> Espera / escaneando   (LED azul, respiracion suave)
 *      G  -> Acceso permitido      (LED verde)  ej: "G:Hola Angel"
 *      D  -> Acceso denegado       (LED rojo)   ej: "D:No reconocido"
 *      F  -> Alerta de fraude      (LED rojo parpadeante)
 *      P  -> Ping                  (responde "PONG")
 *
 *  Respuestas: "READY" al iniciar, "ACK:<CMD>" o "ERR:<motivo>".
 *
 *  Reglas de diseno:
 *    - Lectura serial NO bloqueante (sin readString / readStringUntil).
 *    - Temporizacion con millis(); prohibido delay() en loop().
 *    - Buffer de tamano fijo (sin String dinamico -> sin fragmentar
 *      los 2 KB de SRAM del ATmega328P).
 *
 *  Conexiones (ajustables abajo):
 *    LCD (modo 4 bits): RS=12, EN=11, D4=5, D5=4, D6=3, D7=2
 *    LED RGB (PWM):     R=9,  G=10, B=6   (resistencias de 220 ohm)
 * =====================================================================
 */

#include <LiquidCrystal.h>

// ------------------------- Configuracion -----------------------------
const unsigned long SERIAL_BAUDRATE = 9600UL;
const unsigned long RESULT_DISPLAY_MS = 3000UL;  // tiempo del resultado
const unsigned long SPOOF_BLINK_MS = 200UL;      // parpadeo de alerta
const unsigned long IDLE_PULSE_MS = 20UL;        // paso de "respiracion"

// Cambiar a true si el LED RGB es de ANODO comun.
const bool LED_COMMON_ANODE = false;

const uint8_t PIN_LCD_RS = 12;
const uint8_t PIN_LCD_EN = 11;
const uint8_t PIN_LCD_D4 = 5;
const uint8_t PIN_LCD_D5 = 4;
const uint8_t PIN_LCD_D6 = 3;
const uint8_t PIN_LCD_D7 = 2;

const uint8_t PIN_LED_R = 9;
const uint8_t PIN_LED_G = 10;
const uint8_t PIN_LED_B = 6;

const uint8_t LCD_COLS = 16;
const uint8_t LCD_ROWS = 2;
const uint8_t RX_BUFFER_SIZE = 40;  // 1 cmd + ':' + 16 msg + margen

// --------------------------- Estado ----------------------------------
enum class AccessState : uint8_t { IDLE, GRANTED, DENIED, SPOOF };

LiquidCrystal lcd(PIN_LCD_RS, PIN_LCD_EN,
                  PIN_LCD_D4, PIN_LCD_D5, PIN_LCD_D6, PIN_LCD_D7);

char rxBuffer[RX_BUFFER_SIZE];
uint8_t rxIndex = 0;
bool rxOverflow = false;

AccessState currentState = AccessState::IDLE;
unsigned long stateStartedAt = 0;
unsigned long lastAnimationAt = 0;
uint8_t pulseLevel = 0;
int8_t pulseDirection = 1;
bool spoofLedOn = false;

// ----------------------- Prototipos ----------------------------------
void readSerialNonBlocking();
void processFrame(const char *frame);
void enterState(AccessState state, const char *title, const char *msg);
void updateStateTimeout(unsigned long now);
void updateAnimations(unsigned long now);
void setColor(uint8_t r, uint8_t g, uint8_t b);
void printLcd(const char *line1, const char *line2);

// =====================================================================
void setup() {
  pinMode(PIN_LED_R, OUTPUT);
  pinMode(PIN_LED_G, OUTPUT);
  pinMode(PIN_LED_B, OUTPUT);

  lcd.begin(LCD_COLS, LCD_ROWS);
  Serial.begin(SERIAL_BAUDRATE);

  enterState(AccessState::IDLE, "BioAccess", "Escaneando...");
  Serial.println(F("READY"));
}

void loop() {
  const unsigned long now = millis();
  readSerialNonBlocking();
  updateStateTimeout(now);
  updateAnimations(now);
}

// =====================================================================
//  Lectura serial no bloqueante: consume solo los bytes disponibles.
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
      rxOverflow = true;  // descarta hasta el siguiente '\n'
    }
  }
}

void processFrame(const char *frame) {
  const char command = frame[0];
  const char *message = (frame[1] == ':') ? &frame[2] : "";

  switch (command) {
    case 'I':
      enterState(AccessState::IDLE, "BioAccess", "Escaneando...");
      break;
    case 'G':
      enterState(AccessState::GRANTED, "ACCESO PERMITIDO",
                 message[0] ? message : "Bienvenido");
      break;
    case 'D':
      enterState(AccessState::DENIED, "ACCESO DENEGADO",
                 message[0] ? message : "Intente de nuevo");
      break;
    case 'F':
      enterState(AccessState::SPOOF, "!! ALERTA !!",
                 message[0] ? message : "Fraude detectado");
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
//  Maquina de estados
// =====================================================================
void enterState(AccessState state, const char *title, const char *msg) {
  currentState = state;
  stateStartedAt = millis();
  printLcd(title, msg);

  switch (state) {
    case AccessState::IDLE:
      pulseLevel = 0;
      pulseDirection = 1;
      setColor(0, 0, 0);
      break;
    case AccessState::GRANTED:
      setColor(0, 255, 0);
      break;
    case AccessState::DENIED:
      setColor(255, 0, 0);
      break;
    case AccessState::SPOOF:
      spoofLedOn = true;
      setColor(255, 0, 0);
      break;
  }
}

void updateStateTimeout(unsigned long now) {
  // Resta sin signo: inmune al desborde de millis() (~49.7 dias).
  if (currentState != AccessState::IDLE &&
      now - stateStartedAt >= RESULT_DISPLAY_MS) {
    enterState(AccessState::IDLE, "BioAccess", "Escaneando...");
  }
}

void updateAnimations(unsigned long now) {
  if (currentState == AccessState::IDLE &&
      now - lastAnimationAt >= IDLE_PULSE_MS) {
    lastAnimationAt = now;
    // Efecto "respiracion" azul entre 10 y 255.
    int next = pulseLevel + pulseDirection * 5;
    if (next >= 255 || next <= 10) {
      pulseDirection = -pulseDirection;
      next = constrain(next, 10, 255);
    }
    pulseLevel = static_cast<uint8_t>(next);
    setColor(0, 0, pulseLevel);
  } else if (currentState == AccessState::SPOOF &&
             now - lastAnimationAt >= SPOOF_BLINK_MS) {
    lastAnimationAt = now;
    spoofLedOn = !spoofLedOn;
    setColor(spoofLedOn ? 255 : 0, 0, 0);
  }
}

// =====================================================================
//  Actuadores
// =====================================================================
void setColor(uint8_t r, uint8_t g, uint8_t b) {
  if (LED_COMMON_ANODE) {
    r = 255 - r;
    g = 255 - g;
    b = 255 - b;
  }
  analogWrite(PIN_LED_R, r);
  analogWrite(PIN_LED_G, g);
  analogWrite(PIN_LED_B, b);
}

void printLcd(const char *line1, const char *line2) {
  char row[LCD_COLS + 1];

  lcd.clear();
  lcd.setCursor(0, 0);
  snprintf(row, sizeof(row), "%-16.16s", line1);
  lcd.print(row);

  lcd.setCursor(0, 1);
  snprintf(row, sizeof(row), "%-16.16s", line2);
  lcd.print(row);
}
