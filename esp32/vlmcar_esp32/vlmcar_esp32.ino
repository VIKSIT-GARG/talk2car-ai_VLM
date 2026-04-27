/*
  VLM CAR v2 — ESP32 DevKit V1 (30-pin)
  =======================================
  - Connects to home WiFi (station mode)
  - Brownout detector disabled (prevents resets from current spikes)
  - Serves HTTP API for laptop bridge
  - Reads 2x IR sensors
  - Forwards motor commands to Arduino via Serial2

  WIRING:
    Power:
      Battery 2 (+) → ESP32 VIN      (direct, not through Arduino)
      Battery 2 (+) → Arduino VIN    (direct)
      Battery 2 (−) → GND rail       (common ground)
      Arduino GND   → GND rail
      ESP32 GND     → GND rail

    Serial to Arduino:
      ESP32 GPIO17 (TX2) → Arduino D0 (RX)   [direct wire]
      Arduino D1   (TX)  → 1kΩ → junction → ESP32 GPIO16 (RX2)
                                  2kΩ → GND rail

    IR sensors:
      IR LEFT  VCC → Arduino 5V
      IR LEFT  GND → GND rail
      IR LEFT  OUT → 1kΩ → ESP32 GPIO34

      IR RIGHT VCC → Arduino 5V
      IR RIGHT GND → GND rail
      IR RIGHT OUT → 1kΩ → ESP32 GPIO35

  API ENDPOINTS:
    GET  /state      → JSON system state
    GET  /ir         → JSON IR sensor state
    POST /mode       → set mode {mode: 0|1|2|3}
    POST /cmd        → manual command {cmd,spd,dur}
    POST /vlm_cmd    → VLM step {cmd,spd,dur,ir_check}
    GET  /           → redirect to laptop dashboard
*/

// ── Brownout fix — must be first ─────────────────────────────────────────
#include "esp_err.h"

#include <WiFi.h>
#include <WebServer.h>
#include <ArduinoJson.h>

// ── WiFi credentials ──────────────────────────────────────────────────────
const char* WIFI_SSID = "your wifi name";
const char* WIFI_PASS = "your wifi password";

// ── Pins ──────────────────────────────────────────────────────────────────
#define IR_LEFT  34   // input only pin — perfect for sensors
#define IR_RIGHT 35   // input only pin
#define ARD_RX   16   // receives from Arduino TX (via voltage divider) //rx2
#define ARD_TX   17   // sends to Arduino RX (direct)   //tx2

// ── Serial2 to Arduino ────────────────────────────────────────────────────
HardwareSerial ArduinoSerial(2);

// ── State ─────────────────────────────────────────────────────────────────
int  mode          = 0;   // 0=idle 1=manual 2=ir_auto 3=vlm
bool irLeft        = false;
bool irRight       = false;
bool vlmIROverride = false;
unsigned long lastIRCheck = 0;

WebServer server(80);

// ── Arduino communication ─────────────────────────────────────────────────

// Blocking send — waits for ACK/DONE up to 5s
String sendToArduino(String cmd) {
  while (ArduinoSerial.available()) ArduinoSerial.read(); // flush
  ArduinoSerial.println(cmd);
  unsigned long t = millis();
  while (millis() - t < 5000) {
    if (ArduinoSerial.available()) {
      String r = ArduinoSerial.readStringUntil('\n');
      r.trim();
      return r;
    }
    delay(10);
  }
  return "TIMEOUT";
}

// Non-blocking send — fire and forget (for IR auto mode)
void sendToArduinoNB(String cmd) {
  while (ArduinoSerial.available()) ArduinoSerial.read();
  ArduinoSerial.println(cmd);
}

// ── IR sensor read ────────────────────────────────────────────────────────
void readIR() {
  // Active LOW — LOW means obstacle detected
  irLeft  = (digitalRead(IR_LEFT)  == LOW);
  irRight = (digitalRead(IR_RIGHT) == LOW);
}

// ── IR auto mode loop (called from loop() when mode==2) ──────────────────
void irAutoStep() {
  if (millis() - lastIRCheck < 120) return; // run every 120ms
  lastIRCheck = millis();
  readIR();

  if (irLeft && irRight) {
    sendToArduinoNB("S,SPD:0,DUR:0");           // both blocked — stop
  } else if (irLeft && !irRight) {
    sendToArduinoNB("R,SPD:150,DUR:400");        // left blocked — go right
  } else if (!irLeft && irRight) {
    sendToArduinoNB("L,SPD:150,DUR:400");        // right blocked — go left
  } else {
    sendToArduinoNB("F,SPD:160,DUR:0");          // clear — forward
  }
}

// ── HTTP route handlers ───────────────────────────────────────────────────

void handleRoot() {
  // Redirect to laptop dashboard — change IP to your laptop's IP
  server.send(200, "text/html",
    "<html><head>"
    "<meta http-equiv='refresh' content='0;url={your laptop ip}>"
    "</head><body>Redirecting to dashboard...</body></html>"
  );
}

void handleState() {
  readIR();
  JsonDocument doc;
  doc["mode"]        = mode;
  doc["irLeft"]      = irLeft;
  doc["irRight"]     = irRight;
  doc["vlmOverride"] = vlmIROverride;
  String out;
  serializeJson(doc, out);
  server.send(200, "application/json", out);
}

void handleIR() {
  readIR();
  JsonDocument doc;
  doc["irLeft"]  = irLeft;
  doc["irRight"] = irRight;
  String out;
  serializeJson(doc, out);
  server.send(200, "application/json", out);
}

void handleSetMode() {
  if (!server.hasArg("plain")) { server.send(400); return; }
  JsonDocument doc;
  deserializeJson(doc, server.arg("plain"));
  int m = doc["mode"] | 0;
  mode = constrain(m, 0, 3);
  if (mode != 2 && mode != 3) sendToArduino("S,SPD:0,DUR:0");
  vlmIROverride = false;
  server.send(200, "application/json", "{\"ok\":true}");
}

void handleCmd() {
  // Used by manual mode (mode 1)
  if (mode != 1 && mode != 3) {
    server.send(403, "application/json", "{\"ok\":false,\"error\":\"wrong mode\"}");
    return;
  }
  if (!server.hasArg("plain")) { server.send(400); return; }

  JsonDocument doc;
  DeserializationError err = deserializeJson(doc, server.arg("plain"));
  if (err) { server.send(400, "application/json", "{\"ok\":false,\"error\":\"json\"}"); return; }

  String cmd = doc["cmd"] | "S";
  int spd    = doc["spd"] | 160;
  int dur    = doc["dur"] | 0;

  // Non-blocking for manual — snappy response
  sendToArduinoNB(cmd + ",SPD:" + spd + ",DUR:" + dur);
  server.send(200, "application/json", "{\"ok\":true}");
}

void handleVlmCmd() {
  // Used by VLM mode (mode 3) — checks IR before executing
  if (mode != 3) {
    server.send(403, "application/json", "{\"ok\":false,\"error\":\"not vlm mode\"}");
    return;
  }
  if (!server.hasArg("plain")) { server.send(400); return; }

  JsonDocument doc;
  deserializeJson(doc, server.arg("plain"));
  String cmd   = doc["cmd"]      | "S";
  int spd      = doc["spd"]      | 160;
  int dur      = doc["dur"]      | 500;
  bool irCheck = doc["ir_check"] | true;

  // Check IR sensors before executing if requested
  if (irCheck) {
    readIR();
    if (irLeft || irRight) {
      sendToArduino("S,SPD:0,DUR:0");
      vlmIROverride = true;
      JsonDocument resp;
      resp["ok"]          = false;
      resp["ir_triggered"] = true;
      resp["irLeft"]      = irLeft;
      resp["irRight"]     = irRight;
      String out;
      serializeJson(resp, out);
      server.send(200, "application/json", out);
      return;
    }
  }

  vlmIROverride = false;
  String ack = sendToArduino(cmd + ",SPD:" + spd + ",DUR:" + dur);
  server.send(200, "application/json",
    "{\"ok\":true,\"ack\":\"" + ack + "\"}");
}

// ── Setup ─────────────────────────────────────────────────────────────────
void setup() {
  // Disable brownout detector FIRST — prevents resets from WiFi current spikes
// brownout disabled via sdkconfig for 2.0.x

  Serial.begin(115200);
  ArduinoSerial.begin(115200, SERIAL_8N1, ARD_RX, ARD_TX);

  pinMode(IR_LEFT,  INPUT);
  pinMode(IR_RIGHT, INPUT);

  // Connect to home WiFi
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);  // auto reconnect if dropped
  WiFi.persistent(true);
  WiFi.begin(WIFI_SSID, WIFI_PASS);

  Serial.print("Connecting to ");
  Serial.print(WIFI_SSID);
  int attempts = 0;
  while (WiFi.status() != WL_CONNECTED && attempts < 40) {
    delay(500);
    Serial.print(".");
    attempts++;
  }

  if (WiFi.status() == WL_CONNECTED) {
    Serial.println("");
    Serial.println("WiFi connected!");
    Serial.print("IP address: ");
    Serial.println(WiFi.localIP());
  } else {
    Serial.println("");
    Serial.println("WiFi FAILED — check SSID/password");
    Serial.println("Continuing anyway...");
  }

  // Register routes
  server.on("/",         HTTP_GET,  handleRoot);
  server.on("/state",    HTTP_GET,  handleState);
  server.on("/ir",       HTTP_GET,  handleIR);
  server.on("/mode",     HTTP_POST, handleSetMode);
  server.on("/cmd",      HTTP_POST, handleCmd);
  server.on("/vlm_cmd",  HTTP_POST, handleVlmCmd);

  server.begin();
  Serial.println("HTTP server started");

  // Give Arduino time to boot then send initial stop
  delay(2000);
  sendToArduino("S,SPD:0,DUR:0");
  Serial.println("Arduino ready");
}

// ── Loop ──────────────────────────────────────────────────────────────────
void loop() {
  server.handleClient();

  // IR auto mode runs continuously
  if (mode == 2) irAutoStep();

  // WiFi watchdog — reconnect if dropped
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("WiFi lost — reconnecting...");
    WiFi.reconnect();
    delay(1000);
  }
}
