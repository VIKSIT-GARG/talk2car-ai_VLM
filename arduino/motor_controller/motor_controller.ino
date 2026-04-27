/*
  VLM CAR v2 — Arduino Uno Motor Controller
  ==========================================
  ONLY job: receive serial commands from ESP32, drive motors.
  Nothing else.

  WIRING:
    L298N ENA  ← Arduino D3  (PWM)
    L298N IN1  ← Arduino D4
    L298N IN2  ← Arduino D5
    L298N IN3  ← Arduino D6
    L298N IN4  ← Arduino D7
    L298N ENB  ← Arduino D11 (PWM)

  COMMAND FORMAT (one line, newline terminated):
    F,SPD:160,DUR:800   forward  at pwm 160 for 800ms then stop
    B,SPD:160,DUR:800   backward at pwm 160 for 800ms then stop
    L,SPD:160,DUR:500   turn left  (right motor full, left motor stopped)
    R,SPD:160,DUR:500   turn right (left motor full, right motor stopped)
    S,SPD:0,DUR:0       stop immediately

  RESPONSE:
    DONE  — after timed move completes
    ACK   — for immediate/stop commands
*/

// ── Motor pins ────────────────────────────────────────────────────────────
#define ENA  3   // Left motor speed  (PWM)
#define IN1  4   // Left motor dir A
#define IN2  5   // Left motor dir B
#define IN3  6   // Right motor dir A
#define IN4  7   // Right motor dir B
#define ENB  11  // Right motor speed (PWM)

// ── Motor functions ───────────────────────────────────────────────────────

void stopAll() {
  analogWrite(ENA, 0);
  analogWrite(ENB, 0);
  digitalWrite(IN1, LOW);
  digitalWrite(IN2, LOW);
  digitalWrite(IN3, LOW);
  digitalWrite(IN4, LOW);
}

void forward(int spd) {
  // Both motors same speed, both forward
  analogWrite(ENA, spd);
  analogWrite(ENB, spd);
  digitalWrite(IN1, HIGH); digitalWrite(IN2, LOW);   // left forward
  digitalWrite(IN3, HIGH); digitalWrite(IN4, LOW);   // right forward
}

void backward(int spd) {
  // Both motors same speed, both backward
  analogWrite(ENA, spd);
  analogWrite(ENB, spd);
  digitalWrite(IN1, LOW); digitalWrite(IN2, HIGH);   // left backward
  digitalWrite(IN3, LOW); digitalWrite(IN4, HIGH);   // right backward
}

void turnLeft(int spd) {
  // Left motor stopped, right motor forward → car rotates left
  analogWrite(ENA, 0);
  analogWrite(ENB, spd);
  digitalWrite(IN1, LOW); digitalWrite(IN2, LOW);    // left stopped
  digitalWrite(IN3, HIGH); digitalWrite(IN4, LOW);   // right forward
}

void turnRight(int spd) {
  // Right motor stopped, left motor forward → car rotates right
  analogWrite(ENA, spd);
  analogWrite(ENB, 0);
  digitalWrite(IN1, HIGH); digitalWrite(IN2, LOW);   // left forward
  digitalWrite(IN3, LOW);  digitalWrite(IN4, LOW);   // right stopped
}

// ── Setup ─────────────────────────────────────────────────────────────────
void setup() {
  Serial.begin(115200);

  pinMode(ENA, OUTPUT); pinMode(IN1, OUTPUT); pinMode(IN2, OUTPUT);
  pinMode(IN3, OUTPUT); pinMode(IN4, OUTPUT); pinMode(ENB, OUTPUT);

  stopAll();
  Serial.println("READY");
}

// ── Loop ──────────────────────────────────────────────────────────────────
void loop() {
  if (!Serial.available()) return;

  String cmd = Serial.readStringUntil('\n');
  cmd.trim();
  if (cmd.length() == 0) return;

  // Parse direction (first character)
  char dir = cmd.charAt(0);

  // Parse SPD value
  int spd = 160; // default
  int spdIdx = cmd.indexOf("SPD:");
  if (spdIdx != -1) {
    spd = cmd.substring(spdIdx + 4).toInt();
    spd = constrain(spd, 0, 255);
  }

  // Parse DUR value
  long dur = 0;
  int durIdx = cmd.indexOf("DUR:");
  if (durIdx != -1) {
    // DUR: is after SPD: so find comma before DUR
    dur = cmd.substring(durIdx + 4).toInt();
  }

  // Execute direction
  if      (dir == 'F') forward(spd);
  else if (dir == 'B') backward(spd);
  else if (dir == 'L') turnLeft(spd);
  else if (dir == 'R') turnRight(spd);
  else if (dir == 'S') { stopAll(); Serial.println("ACK"); return; }
  else { Serial.println("ERR"); return; }

  // If duration given, run for that long then stop
  if (dur > 0) {
    delay(dur);
    stopAll();
    Serial.println("DONE");
  } else {
    // No duration = continuous until next command
    Serial.println("ACK");
  }
}
