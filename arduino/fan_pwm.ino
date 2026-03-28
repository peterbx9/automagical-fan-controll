/*
 * Automagical Fan Control — Arduino Nano PWM Fan Controller
 *
 * Receives target fan speed (0-100%) over USB serial from a Python daemon.
 * Outputs 25kHz PWM signal on pin D9 to control a 4-wire PWM fan.
 * Reads tachometer RPM on pin D2 (interrupt-capable).
 *
 * Safety: If no serial command received within TIMEOUT_MS, ramps to 100%.
 *
 * Serial protocol:
 *   Host sends: "PWM:<0-100>\n"   — set fan speed percentage
 *   Host sends: "RPM?\n"          — request current RPM reading
 *   Arduino replies: "RPM:<value>\n"
 *   Arduino sends: "OK:<pwm%>\n"  — confirms speed set
 *   Arduino sends: "FAILSAFE\n"   — timeout triggered, fan at 100%
 */

#define FAN_PWM_PIN 9       // Timer1 OC1A — 25kHz PWM output
#define FAN_TACH_PIN 2      // Interrupt 0 — tachometer input
#define SERIAL_BAUD 115200
#define TIMEOUT_MS 10000    // 10 seconds without command = failsafe
#define MIN_PWM_PCT 20      // Minimum fan speed to prevent stall

volatile unsigned long tachPulseCount = 0;
unsigned long lastTachRead = 0;
unsigned long lastCommandTime = 0;
unsigned int currentRPM = 0;
int currentPwmPct = 100;  // Start at 100% until daemon connects
bool failsafeActive = true;

void tachISR() {
  tachPulseCount++;
}

void setupTimer1_25kHz() {
  /* Configure Timer1 for 25kHz PWM on pin D9 (OC1A).
   * Mode 10: phase-correct PWM with ICR1 as TOP.
   * 16MHz / (2 * 1 * 320) = 25kHz */
  TCCR1A = 0;
  TCCR1B = 0;
  TCCR1A = _BV(COM1A1) | _BV(WGM11);
  TCCR1B = _BV(WGM13) | _BV(CS10);   // No prescaler
  ICR1 = 320;                          // TOP value for 25kHz
  OCR1A = 320;                         // Start at 100% duty
}

void setFanPwm(int percent) {
  if (percent < 0) percent = 0;
  if (percent > 100) percent = 100;
  if (percent > 0 && percent < MIN_PWM_PCT) percent = MIN_PWM_PCT;
  currentPwmPct = percent;
  OCR1A = (unsigned int)((long)percent * 320 / 100);
}

void updateRPM() {
  /* Read RPM every second. Most fans produce 2 pulses per revolution. */
  unsigned long now = millis();
  if (now - lastTachRead >= 1000) {
    noInterrupts();
    unsigned long pulses = tachPulseCount;
    tachPulseCount = 0;
    interrupts();
    currentRPM = (pulses * 60) / 2;
    lastTachRead = now;
  }
}

void processSerial() {
  static char buf[32];
  static byte idx = 0;

  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      if (idx > 0) {
        buf[idx] = '\0';
        handleCommand(buf);
        idx = 0;
      }
    } else if (idx < sizeof(buf) - 1) {
      buf[idx++] = c;
    }
  }
}

void handleCommand(const char* cmd) {
  lastCommandTime = millis();

  if (strncmp(cmd, "PWM:", 4) == 0) {
    int val = atoi(cmd + 4);
    setFanPwm(val);
    failsafeActive = false;
    Serial.print("OK:");
    Serial.println(currentPwmPct);
  } else if (strcmp(cmd, "RPM?") == 0) {
    Serial.print("RPM:");
    Serial.println(currentRPM);
  } else if (strcmp(cmd, "PING") == 0) {
    Serial.println("PONG");
  }
}

void checkTimeout() {
  if (!failsafeActive && (millis() - lastCommandTime > TIMEOUT_MS)) {
    setFanPwm(100);
    failsafeActive = true;
    Serial.println("FAILSAFE");
  }
}

void setup() {
  Serial.begin(SERIAL_BAUD);
  pinMode(FAN_PWM_PIN, OUTPUT);
  pinMode(FAN_TACH_PIN, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(FAN_TACH_PIN), tachISR, FALLING);
  setupTimer1_25kHz();
  setFanPwm(100);  // Full speed until daemon takes over
  lastCommandTime = millis();
  Serial.println("AUTOMAGICAL-FAN-READY");
}

void loop() {
  processSerial();
  updateRPM();
  checkTimeout();
}
