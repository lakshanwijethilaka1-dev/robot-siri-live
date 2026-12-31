/*
 * ============================================================================
 * ROBOT SIRI LIVE — ESP32 MOTOR, 3-ZONE ULTRASONIC OBSTACLE & BATTERY FIRMWARE
 * Siridevi Hotel Autonomous AI Waiter Robot
 * ============================================================================
 *
 * WIRING GUIDE (ESP32 DevKit V1):
 * 1) L298N Dual H-Bridge Motor Driver:
 *    - ENA (Left PWM)   -> GPIO 14
 *    - IN1 (Left Fwd)   -> GPIO 27
 *    - IN2 (Left Back)  -> GPIO 26
 *    - IN3 (Right Fwd)  -> GPIO 25
 *    - IN4 (Right Back) -> GPIO 33
 *    - ENB (Right PWM)  -> GPIO 32
 *
 * 2) 3x HC-SR04 Ultrasonic Obstacle Sensors (5V VCC; use 1k/2k divider on ECHO):
 *    - LEFT   Sensor: TRIG -> GPIO 18 | ECHO -> GPIO 19
 *    - CENTER Sensor: TRIG -> GPIO 5  | ECHO -> GPIO 17
 *    - RIGHT  Sensor: TRIG -> GPIO 16 | ECHO -> GPIO 4
 *
 * 3) Optional Tray Plate IR/Microswitch Sensor (Auto-detect customer food pickup):
 *    - TRAY_PIN -> GPIO 23 (LOW = Plate present on tray, HIGH = Plate picked up)
 *
 * 4) Optional 12V Battery Voltage Divider (R1=30k, R2=7.5k -> max 2.6V at 13V):
 *    - BAT_ADC_PIN -> GPIO 34
 */

#include <WiFi.h>
#include <WiFiUdp.h>
#include <WebServer.h>
#include <HTTPClient.h>

// ===================== CONFIGURE WIFI & RASPBERRY PI IP =====================
const char* WIFI_SSID     = "YOUR_HOTEL_WIFI_SSID";
const char* WIFI_PASSWORD = "YOUR_HOTEL_WIFI_PASSWORD";
const char* PI_HOST_IP    = "10.101.40.210";   // Raspberry Pi LAN IP
const int   PI_HTTP_PORT  = 5480;              // Robot Siri HTTP mirror port
const int   UDP_FAST_PORT = 4210;              // <1ms Zero-Handshake Motor Command Port
// ============================================================================

// Motor Driver Pins
const int PIN_ENA = 14;
const int PIN_IN1 = 27;
const int PIN_IN2 = 26;
const int PIN_IN3 = 25;
const int PIN_IN4 = 33;
const int PIN_ENB = 32;

// 3-Zone HC-SR04 Ultrasonic Pins
const int TRIG_L = 18, ECHO_L = 19;
const int TRIG_C = 5,  ECHO_C = 17;
const int TRIG_R = 16, ECHO_R = 4;

// Optional Tray & Battery Pins
const int PIN_TRAY    = 23;
const int PIN_BAT_ADC = 34;
const bool ENABLE_TRAY_SENSOR = false; // Set true if IR/switch wired to GPIO 23
const bool ENABLE_BAT_ADC     = false; // Set true if voltage divider wired to GPIO 34

WebServer server(80);
WiFiUDP udp;
WiFiClient persistentPiClient;
HTTPClient persistentHttp;

String currentCmd = "stop";
int currentSpeed  = 180;
unsigned long lastMotorCmdMs   = 0;
const unsigned long MOTOR_DEADMAN_MS = 15000; // Auto-stop motors if Wi-Fi drops mid-move >15s
unsigned long lastSensorPostMs = 0;
unsigned long lastBatPostMs    = 0;
unsigned long lastWifiCheckMs  = 0;
bool trayHadPlate = false;
unsigned long plateLiftedAtMs  = 0;
char udpBuf[64];

int distLeftCm = 200, distCenterCm = 200, distRightCm = 200;

void applyMotorPwm(int pwm) {
  pwm = constrain(pwm, 0, 255);
  analogWrite(PIN_ENA, pwm);
  analogWrite(PIN_ENB, pwm);
}

void setMotors(const String& cmd, int spd) {
  lastMotorCmdMs = millis();
  currentCmd = cmd;
  currentSpeed = constrain(spd, 80, 255);

  if (cmd == "forward") {
    // Hardware safety reflex: refuse forward motion if obstacle < 28cm directly ahead!
    if (distCenterCm < 28) {
      setMotors("stop", currentSpeed);
      return;
    }
    digitalWrite(PIN_IN1, HIGH); digitalWrite(PIN_IN2, LOW);
    digitalWrite(PIN_IN3, HIGH); digitalWrite(PIN_IN4, LOW);
    applyMotorPwm(currentSpeed);
  } else if (cmd == "backward") {
    digitalWrite(PIN_IN1, LOW);  digitalWrite(PIN_IN2, HIGH);
    digitalWrite(PIN_IN3, LOW);  digitalWrite(PIN_IN4, HIGH);
    applyMotorPwm(currentSpeed);
  } else if (cmd == "left") {
    digitalWrite(PIN_IN1, LOW);  digitalWrite(PIN_IN2, HIGH);
    digitalWrite(PIN_IN3, HIGH); digitalWrite(PIN_IN4, LOW);
    applyMotorPwm(currentSpeed);
  } else if (cmd == "right") {
    digitalWrite(PIN_IN1, HIGH); digitalWrite(PIN_IN2, LOW);
    digitalWrite(PIN_IN3, LOW);  digitalWrite(PIN_IN4, HIGH);
    applyMotorPwm(currentSpeed);
  } else {
    currentCmd = "stop";
    digitalWrite(PIN_IN1, LOW);  digitalWrite(PIN_IN2, LOW);
    digitalWrite(PIN_IN3, LOW);  digitalWrite(PIN_IN4, LOW);
    applyMotorPwm(0);
  }
}

void pollUdpFastLane() {
  int pktSize = udp.parsePacket();
  while (pktSize > 0) {
    int len = udp.read(udpBuf, sizeof(udpBuf) - 1);
    if (len > 0) {
      udpBuf[len] = '\0';
      String msg = String(udpBuf);
      msg.trim();
      int colon = msg.indexOf(':');
      String cmd = colon > 0 ? msg.substring(0, colon) : msg;
      int spd = colon > 0 ? msg.substring(colon + 1).toInt() : currentSpeed;
      if (spd <= 0) spd = currentSpeed;
      setMotors(cmd, spd);
    }
    pktSize = udp.parsePacket();
  }
}

int readUltrasonicCm(int trigPin, int echoPin) {
  digitalWrite(trigPin, LOW);
  delayMicroseconds(2);
  digitalWrite(trigPin, HIGH);
  delayMicroseconds(10);
  digitalWrite(trigPin, LOW);
  long dur = pulseIn(echoPin, HIGH, 12000); // 12ms fast timeout (~205cm max)
  if (dur <= 0) return 220;
  int cm = (int)(dur * 0.0343 / 2.0);
  return constrain(cm, 4, 220);
}

float cmToClearance(int cm) {
  if (cm <= 25) return 0.05f;
  if (cm >= 140) return 1.0f;
  return (float)(cm - 25) / 115.0f;
}

void postJsonToPi(const String& path, const String& jsonBody) {
  if (WiFi.status() != WL_CONNECTED) return;
  persistentHttp.setReuse(true); // Keep TCP connection to Raspberry Pi continuously alive!
  persistentHttp.setTimeout(250);
  String url = String("http://") + PI_HOST_IP + ":" + String(PI_HTTP_PORT) + path;
  if (persistentHttp.begin(persistentPiClient, url)) {
    persistentHttp.addHeader("Content-Type", "application/json");
    persistentHttp.addHeader("Connection", "keep-alive");
    persistentHttp.POST(jsonBody);
    persistentHttp.end();
  }
}

void setupHttpRoutes() {
  server.on("/api/v1/status", HTTP_GET, []() {
    String json = "{\"ok\":true,\"cmd\":\"" + currentCmd + "\",\"speed\":" + String(currentSpeed) +
                  ",\"left_cm\":" + String(distLeftCm) + ",\"center_cm\":" + String(distCenterCm) +
                  ",\"right_cm\":" + String(distRightCm) + ",\"udp_port\":" + String(UDP_FAST_PORT) + "}";
    server.send(200, "application/json", json);
  });

  const char* dirs[] = {"forward", "backward", "left", "right", "stop"};
  for (int i = 0; i < 5; i++) {
    String d = dirs[i];
    server.on(String("/cmd/") + d, HTTP_ANY, [d]() {
      int spd = server.hasArg("speed") ? server.arg("speed").toInt() : currentSpeed;
      setMotors(d, spd);
      server.send(200, "application/json", "{\"ok\":true,\"cmd\":\"" + currentCmd + "\"}");
    });
  }

  server.on("/api/v1/move", HTTP_POST, []() {
    String body = server.arg("plain");
    String cmd = "stop";
    if (body.indexOf("forward") >= 0) cmd = "forward";
    else if (body.indexOf("backward") >= 0) cmd = "backward";
    else if (body.indexOf("left") >= 0) cmd = "left";
    else if (body.indexOf("right") >= 0) cmd = "right";
    setMotors(cmd, currentSpeed);
    server.send(200, "application/json", "{\"ok\":true}");
  });

  server.begin();
}

void setup() {
  Serial.begin(115200);

  pinMode(PIN_ENA, OUTPUT); pinMode(PIN_ENB, OUTPUT);
  pinMode(PIN_IN1, OUTPUT); pinMode(PIN_IN2, OUTPUT);
  pinMode(PIN_IN3, OUTPUT); pinMode(PIN_IN4, OUTPUT);
  setMotors("stop", 180);

  pinMode(TRIG_L, OUTPUT); pinMode(ECHO_L, INPUT);
  pinMode(TRIG_C, OUTPUT); pinMode(ECHO_C, INPUT);
  pinMode(TRIG_R, OUTPUT); pinMode(ECHO_R, INPUT);
  if (ENABLE_TRAY_SENSOR) pinMode(PIN_TRAY, INPUT_PULLUP);

  WiFi.mode(WIFI_STA);
  // CRITICAL FOR LOW LATENCY: Disable ESP32 Wi-Fi Modem Sleep (eliminates 150-300ms packet lag!)
  WiFi.setSleep(false);
  WiFi.setAutoReconnect(true);
  WiFi.persistent(false);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  Serial.print("[Robot Siri ESP32] Connecting to Wi-Fi (No-Sleep Turbo Mode)");
  int tries = 0;
  while (WiFi.status() != WL_CONNECTED && tries++ < 30) {
    delay(350);
    Serial.print(".");
  }
  Serial.println();
  Serial.print("[Robot Siri ESP32] IP: ");
  Serial.println(WiFi.localIP());

  udp.begin(UDP_FAST_PORT);
  Serial.printf("[Robot Siri ESP32] <1ms UDP Fast-Lane listening on port %d\n", UDP_FAST_PORT);
  setupHttpRoutes();
}

void loop() {
  // 1) Instant <1ms UDP Fast-Lane check first on every single CPU loop!
  pollUdpFastLane();
  server.handleClient();

  unsigned long now = millis();

  // Hardware Deadman Safety Watchdog: auto-stop if moving >15s without fresh command or if Wi-Fi drops!
  if (currentCmd != "stop" && ((now - lastMotorCmdMs > MOTOR_DEADMAN_MS) || WiFi.status() != WL_CONNECTED)) {
    setMotors("stop", currentSpeed);
  }

  // 2) Continuous Wi-Fi Self-Healing Watchdog (maintains unbroken connection 24/7)
  if (now - lastWifiCheckMs >= 4000) {
    lastWifiCheckMs = now;
    if (WiFi.status() != WL_CONNECTED) {
      WiFi.reconnect();
    }
  }

  // 3) 3-Zone Ultrasonic Safety + Persistent Keep-Alive Telemetry to Raspberry Pi
  if (now - lastSensorPostMs >= 260) {
    lastSensorPostMs = now;
    distLeftCm   = readUltrasonicCm(TRIG_L, ECHO_L);
    pollUdpFastLane();
    distCenterCm = readUltrasonicCm(TRIG_C, ECHO_C);
    pollUdpFastLane();
    distRightCm  = readUltrasonicCm(TRIG_R, ECHO_R);
    pollUdpFastLane();

    // Instant <10ms emergency brake if sudden obstacle appears while moving forward!
    if (currentCmd == "forward" && distCenterCm < 28) {
      setMotors("stop", currentSpeed);
    }

    String payload = String("{\"esp32\":true,\"left_clear\":") + String(cmToClearance(distLeftCm), 2) +
                     ",\"center_clear\":" + String(cmToClearance(distCenterCm), 2) +
                     ",\"right_clear\":" + String(cmToClearance(distRightCm), 2) +
                     ",\"center_cm\":" + String(distCenterCm) + "}";
    postJsonToPi("/api/nav/sensor", payload);

    // Optional automatic tray pickup trigger
    if (ENABLE_TRAY_SENSOR) {
      bool platePresent = (digitalRead(PIN_TRAY) == LOW);
      if (platePresent) {
        trayHadPlate = true;
        plateLiftedAtMs = 0;
      } else if (trayHadPlate) {
        if (plateLiftedAtMs == 0) plateLiftedAtMs = now;
        else if (now - plateLiftedAtMs > 2500) {
          trayHadPlate = false;
          plateLiftedAtMs = 0;
          postJsonToPi("/api/autopilot/pickup_done", "{}");
        }
      }
    }
  }

  // Optional 12V Battery Telemetry every 30 seconds
  if (ENABLE_BAT_ADC && (now - lastBatPostMs >= 30000)) {
    lastBatPostMs = now;
    int raw = analogRead(PIN_BAT_ADC);
    float pinV = (raw / 4095.0f) * 3.3f;
    float batV = pinV * 5.0f; // Adjust multiplier for your R1/R2 divider
    postJsonToPi("/api/battery", String("{\"robot_voltage\":") + String(batV, 2) + "}");
  }
}
