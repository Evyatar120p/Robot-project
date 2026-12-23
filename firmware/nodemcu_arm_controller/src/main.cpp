/*
 * 5-DOF Robotic Arm + Gripper Controller (NodeMCU ESP8266 + PCA9685)
 * Features:
 *   - Smooth non-blocking motion interpolation (prevents MG996R current spikes)
 *   - Per-joint software angle limits
 *   - Built-in Wi-Fi Access Point (RobotArm-AP) with responsive Web UI
 *   - Waypoint recording & playback
 *   - Serial JSON API for Python kinematics control
 */

#include <Arduino.h>
#include <Wire.h>
#include <ESP8266WiFi.h>
#include <ESP8266WebServer.h>
#include <Adafruit_PWMServoDriver.h>
#include <ArduinoJson.h>

// --- Configuration ---
static const char* AP_SSID = "RobotArm-AP";
static const char* AP_PASS = "12345678";

static const uint8_t NUM_JOINTS = 6;
static const uint8_t LED_READY_PIN = D6;  // GPIO12
static const uint8_t LED_MOVING_PIN = D7; // GPIO13
static const uint8_t PCA_OE_PIN = D5;     // GPIO14 (LOW = enabled, HIGH = disabled)

static const uint16_t SERVO_FREQ_HZ = 50;
static const uint32_t MOTION_TICK_MS = 20; // 50 Hz update loop
static const uint8_t MAX_WAYPOINTS = 16;

struct JointConfig {
  const char* name;
  uint8_t channel;
  float minDeg;
  float maxDeg;
  float homeDeg;
  uint16_t minUs;
  uint16_t maxUs;
};

static const JointConfig JOINTS[NUM_JOINTS] = {
  {"Base",        0, 10.0f, 170.0f, 90.0f, 500, 2500},
  {"Shoulder",    1, 20.0f, 160.0f, 90.0f, 500, 2500},
  {"Elbow",       2, 15.0f, 165.0f, 90.0f, 500, 2500},
  {"Wrist Pitch", 3, 15.0f, 165.0f, 90.0f, 500, 2500},
  {"Wrist Roll",  4, 10.0f, 170.0f, 90.0f, 500, 2500},
  {"Gripper",     5, 40.0f, 130.0f, 90.0f, 500, 2500}
};

Adafruit_PWMServoDriver pwm = Adafruit_PWMServoDriver(0x40);
ESP8266WebServer server(80);

float currentDeg[NUM_JOINTS];
float targetDeg[NUM_JOINTS];
float maxSpeedDegPerSec = 45.0f; // Gentle default speed for MG996R
bool estopActive = false;
bool isMoving = false;
uint32_t lastMotionTick = 0;

// Waypoint playback state
float waypoints[MAX_WAYPOINTS][NUM_JOINTS];
uint8_t waypointCount = 0;
bool playingSequence = false;
uint8_t currentWaypointIdx = 0;
uint32_t waypointDwellStart = 0;
static const uint32_t WAYPOINT_DWELL_MS = 600;

// --- Servo Helpers ---
uint16_t degToUs(uint8_t j, float deg) {
  deg = constrain(deg, JOINTS[j].minDeg, JOINTS[j].maxDeg);
  float ratio = deg / 180.0f;
  return (uint16_t)(JOINTS[j].minUs + ratio * (JOINTS[j].maxUs - JOINTS[j].minUs));
}

void writeJoint(uint8_t j, float deg) {
  if (estopActive) return;
  pwm.writeMicroseconds(JOINTS[j].channel, degToUs(j, deg));
}

void setTargetAngle(uint8_t j, float deg) {
  if (j >= NUM_JOINTS) return;
  targetDeg[j] = constrain(deg, JOINTS[j].minDeg, JOINTS[j].maxDeg);
}

void goHome() {
  playingSequence = false;
  estopActive = false;
  digitalWrite(PCA_OE_PIN, LOW);
  for (uint8_t j = 0; j < NUM_JOINTS; j++) {
    setTargetAngle(j, JOINTS[j].homeDeg);
  }
}

void triggerEstop() {
  estopActive = true;
  playingSequence = false;
  digitalWrite(PCA_OE_PIN, HIGH);
  for (uint8_t j = 0; j < NUM_JOINTS; j++) {
    pwm.setPWM(JOINTS[j].channel, 0, 0);
    targetDeg[j] = currentDeg[j];
  }
}

void releaseEstop() {
  estopActive = false;
  digitalWrite(PCA_OE_PIN, LOW);
  for (uint8_t j = 0; j < NUM_JOINTS; j++) {
    writeJoint(j, currentDeg[j]);
  }
}

// --- Smooth Motion Loop ---
void updateMotion() {
  uint32_t now = millis();
  if (now - lastMotionTick < MOTION_TICK_MS) return;
  float dt = (now - lastMotionTick) / 1000.0f;
  lastMotionTick = now;

  if (estopActive) {
    isMoving = false;
    digitalWrite(LED_MOVING_PIN, LOW);
    return;
  }

  float maxStep = maxSpeedDegPerSec * dt;
  bool anyMoved = false;

  for (uint8_t j = 0; j < NUM_JOINTS; j++) {
    float diff = targetDeg[j] - currentDeg[j];
    if (fabsf(diff) > 0.15f) {
      if (fabsf(diff) <= maxStep) {
        currentDeg[j] = targetDeg[j];
      } else {
        currentDeg[j] += (diff > 0 ? maxStep : -maxStep);
      }
      writeJoint(j, currentDeg[j]);
      anyMoved = true;
    }
  }

  isMoving = anyMoved;
  digitalWrite(LED_MOVING_PIN, isMoving ? HIGH : LOW);

  // Waypoint playback progression
  if (playingSequence && waypointCount > 0 && !isMoving) {
    if (waypointDwellStart == 0) {
      waypointDwellStart = now;
    } else if (now - waypointDwellStart >= WAYPOINT_DWELL_MS) {
      waypointDwellStart = 0;
      currentWaypointIdx = (currentWaypointIdx + 1) % waypointCount;
      for (uint8_t j = 0; j < NUM_JOINTS; j++) {
        setTargetAngle(j, waypoints[currentWaypointIdx][j]);
      }
    }
  }
}

// --- Web UI (Stored in Flash) ---
const char INDEX_HTML[] PROGMEM = R"rawliteral(
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>5-DOF Robotic Arm Controller</title>
<style>
  body { font-family: system-ui, sans-serif; background:#0f172a; color:#f1f5f9; margin:0; padding:16px; }
  .card { max-width:520px; margin:0 auto; background:#1e293b; border-radius:14px; padding:18px; box-shadow:0 8px 24px rgba(0,0,0,.35); }
  h1 { font-size:1.3rem; margin:0 0 14px; text-align:center; color:#38bdf8; }
  .row { margin:12px 0; }
  .lbl { display:flex; justify-content:space-between; font-size:.95rem; margin-bottom:4px; }
  input[type=range] { width:100%; accent-color:#38bdf8; }
  .btns { display:grid; grid-template-columns:1fr 1fr; gap:10px; margin-top:16px; }
  button { padding:10px; border:0; border-radius:8px; font-weight:600; cursor:pointer; font-size:.95rem; }
  .primary { background:#0284c7; color:#fff; }
  .danger { background:#dc2626; color:#fff; }
  .ok { background:#16a34a; color:#fff; }
  .muted { background:#475569; color:#fff; }
  #status { text-align:center; margin-top:12px; font-size:.85rem; color:#94a3b8; }
</style>
</head>
<body>
<div class="card">
  <h1>5-DOF Robotic Arm Controller (6x MG996R)</h1>
  <div id="sliders"></div>
  <div class="row">
    <div class="lbl"><span>Motion Speed (deg/s)</span><span id="spdVal">45</span></div>
    <input type="range" id="speed" min="10" max="120" value="45" oninput="setSpeed(this.value)">
  </div>
  <div class="btns">
    <button class="primary" onclick="api('/api/home')">Home (90°)</button>
    <button class="danger" onclick="api('/api/estop')">E-Stop</button>
    <button class="ok" onclick="api('/api/wp/add')">+ Save Waypoint</button>
    <button class="primary" onclick="api('/api/wp/play')">Play Sequence</button>
    <button class="muted" onclick="api('/api/wp/clear')">Clear Waypoints</button>
    <button class="ok" onclick="api('/api/resume')">Release E-Stop</button>
  </div>
  <div id="status">Connecting...</div>
</div>
<script>
const joints = [
  {i:0, n:'Base (Yaw)', min:10, max:170},
  {i:1, n:'Shoulder (Pitch)', min:20, max:160},
  {i:2, n:'Elbow (Pitch)', min:15, max:165},
  {i:3, n:'Wrist Pitch', min:15, max:165},
  {i:4, n:'Wrist Roll', min:10, max:170},
  {i:5, n:'Gripper', min:40, max:130}
];
const box = document.getElementById('sliders');
joints.forEach(j => {
  box.innerHTML += `<div class="row">
    <div class="lbl"><span>${j.n}</span><span id="v${j.i}">90°</span></div>
    <input type="range" id="j${j.i}" min="${j.min}" max="${j.max}" value="90"
      oninput="document.getElementById('v${j.i}').textContent=this.value+'°'; sendJoint(${j.i}, this.value)">
  </div>`;
});
let timers = {};
function sendJoint(i, val) {
  clearTimeout(timers[i]);
  timers[i] = setTimeout(() => fetch(`/api/joint?ch=${i}&deg=${val}`), 40);
}
function setSpeed(val) {
  document.getElementById('spdVal').textContent = val;
  fetch(`/api/speed?v=${val}`);
}
function api(url) {
  fetch(url).then(r => r.json()).then(d => {
    document.getElementById('status').textContent = d.msg || 'Done';
    syncState();
  });
}
function syncState() {
  fetch('/api/state').then(r => r.json()).then(d => {
    d.target.forEach((a, i) => {
      document.getElementById('j'+i).value = Math.round(a);
      document.getElementById('v'+i).textContent = Math.round(a) + '°';
    });
    document.getElementById('status').textContent =
      (d.estop ? 'E-STOP ACTIVE' : (d.playing ? 'Playing sequence' : 'Ready')) +
      ` | Saved waypoints: ${d.waypoints}`;
  }).catch(() => {});
}
syncState();
setInterval(syncState, 2000);
</script>
</body>
</html>
)rawliteral";

// --- HTTP Handlers ---
void handleState() {
  JsonDocument doc;
  JsonArray cur = doc["current"].to<JsonArray>();
  JsonArray tgt = doc["target"].to<JsonArray>();
  for (uint8_t j = 0; j < NUM_JOINTS; j++) {
    cur.add(currentDeg[j]);
    tgt.add(targetDeg[j]);
  }
  doc["speed"] = maxSpeedDegPerSec;
  doc["estop"] = estopActive;
  doc["moving"] = isMoving;
  doc["waypoints"] = waypointCount;
  doc["playing"] = playingSequence;

  String out;
  serializeJson(doc, out);
  server.send(200, "application/json", out);
}

void setupWebServer() {
  server.on("/", HTTP_GET, []() {
    server.send_P(200, "text/html", INDEX_HTML);
  });
  server.on("/api/state", HTTP_GET, handleState);
  server.on("/api/joint", HTTP_GET, []() {
    if (!server.hasArg("ch") || !server.hasArg("deg")) {
      server.send(400, "application/json", "{\"msg\":\"missing args\"}");
      return;
    }
    playingSequence = false;
    uint8_t ch = (uint8_t)server.arg("ch").toInt();
    float deg = server.arg("deg").toFloat();
    setTargetAngle(ch, deg);
    server.send(200, "application/json", "{\"msg\":\"ok\"}");
  });
  server.on("/api/speed", HTTP_GET, []() {
    if (server.hasArg("v")) {
      maxSpeedDegPerSec = constrain(server.arg("v").toFloat(), 5.0f, 180.0f);
    }
    server.send(200, "application/json", "{\"msg\":\"Speed updated\"}");
  });
  server.on("/api/home", HTTP_GET, []() {
    goHome();
    server.send(200, "application/json", "{\"msg\":\"Returning to home (90 deg)\"}");
  });
  server.on("/api/estop", HTTP_GET, []() {
    triggerEstop();
    server.send(200, "application/json", "{\"msg\":\"E-Stop triggered\"}");
  });
  server.on("/api/resume", HTTP_GET, []() {
    releaseEstop();
    server.send(200, "application/json", "{\"msg\":\"E-Stop released\"}");
  });
  server.on("/api/wp/add", HTTP_GET, []() {
    if (waypointCount < MAX_WAYPOINTS) {
      for (uint8_t j = 0; j < NUM_JOINTS; j++) {
        waypoints[waypointCount][j] = targetDeg[j];
      }
      waypointCount++;
      server.send(200, "application/json", "{\"msg\":\"Waypoint saved\"}");
    } else {
      server.send(400, "application/json", "{\"msg\":\"Waypoint buffer full\"}");
    }
  });
  server.on("/api/wp/play", HTTP_GET, []() {
    if (waypointCount == 0) {
      server.send(400, "application/json", "{\"msg\":\"No saved waypoints\"}");
      return;
    }
    estopActive = false;
    digitalWrite(PCA_OE_PIN, LOW);
    playingSequence = true;
    currentWaypointIdx = 0;
    waypointDwellStart = 0;
    for (uint8_t j = 0; j < NUM_JOINTS; j++) {
      setTargetAngle(j, waypoints[0][j]);
    }
    server.send(200, "application/json", "{\"msg\":\"Playing waypoint sequence\"}");
  });
  server.on("/api/wp/clear", HTTP_GET, []() {
    playingSequence = false;
    waypointCount = 0;
    server.send(200, "application/json", "{\"msg\":\"Waypoints cleared\"}");
  });

  server.begin();
}

// --- Serial JSON API (for Python Kinematics) ---
void handleSerial() {
  if (!Serial.available()) return;
  String line = Serial.readStringUntil('\n');
  line.trim();
  if (line.length() == 0) return;

  JsonDocument doc;
  DeserializationError err = deserializeJson(doc, line);
  if (err) {
    Serial.println(F("{\"ok\":false,\"err\":\"invalid_json\"}"));
    return;
  }

  const char* cmd = doc["cmd"] | "";
  if (strcmp(cmd, "move") == 0) {
    playingSequence = false;
    if (doc["speed"].is<float>()) {
      maxSpeedDegPerSec = constrain(doc["speed"].as<float>(), 5.0f, 180.0f);
    }
    JsonArray arr = doc["angles"];
    if (!arr.isNull() && arr.size() == NUM_JOINTS) {
      for (uint8_t j = 0; j < NUM_JOINTS; j++) {
        setTargetAngle(j, arr[j].as<float>());
      }
      Serial.println(F("{\"ok\":true,\"cmd\":\"move\"}"));
    } else {
      Serial.println(F("{\"ok\":false,\"err\":\"expected_6_angles\"}"));
    }
  } else if (strcmp(cmd, "home") == 0) {
    goHome();
    Serial.println(F("{\"ok\":true,\"cmd\":\"home\"}"));
  } else if (strcmp(cmd, "stop") == 0) {
    triggerEstop();
    Serial.println(F("{\"ok\":true,\"cmd\":\"stop\"}"));
  } else {
    Serial.println(F("{\"ok\":false,\"err\":\"unknown_cmd\"}"));
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(LED_READY_PIN, OUTPUT);
  pinMode(LED_MOVING_PIN, OUTPUT);
  pinMode(PCA_OE_PIN, OUTPUT);
  digitalWrite(PCA_OE_PIN, LOW);
  digitalWrite(LED_READY_PIN, LOW);
  digitalWrite(LED_MOVING_PIN, LOW);

  Wire.begin(D2, D1); // SDA=D2 (GPIO4), SCL=D1 (GPIO5)
  pwm.begin();
  pwm.setOscillatorFrequency(27000000);
  pwm.setPWMFreq(SERVO_FREQ_HZ);
  delay(20);

  // Staggered home initialization
  for (uint8_t j = 0; j < NUM_JOINTS; j++) {
    currentDeg[j] = JOINTS[j].homeDeg;
    targetDeg[j] = JOINTS[j].homeDeg;
    writeJoint(j, currentDeg[j]);
    delay(200);
  }

  WiFi.mode(WIFI_AP);
  WiFi.softAP(AP_SSID, AP_PASS);
  Serial.print(F("\nRobotArm AP started. IP: "));
  Serial.println(WiFi.softAPIP());

  setupWebServer();
  digitalWrite(LED_READY_PIN, HIGH);
}

void loop() {
  server.handleClient();
  handleSerial();
  updateMotion();
}
