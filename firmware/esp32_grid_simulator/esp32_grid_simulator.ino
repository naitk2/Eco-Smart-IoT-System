#include <WiFi.h>
#include <PubSubClient.h>

// Eco-Smart IoT System: ESP32 Smart Energy Grid simulator
// Libraries required in Arduino IDE: PubSubClient by Nick O'Leary.

const char* WIFI_SSID = "YOUR_WIFI_SSID";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";
const char* MQTT_BROKER = "192.168.1.10";
const uint16_t MQTT_PORT = 1883;
const char* DEVICE_ID = "esp32-grid-node-01";

const char* TELEMETRY_TOPIC = "eco-grid/santa-cruz/node-01/telemetry";
const char* ALERT_TOPIC = "eco-grid/santa-cruz/node-01/alerts";
const char* COMMAND_TOPIC = "eco-grid/santa-cruz/node-01/commands";

const int CRITICAL_LIMIT_WATTS = 2000;
const unsigned long PUBLISH_INTERVAL_MS = 5000;

WiFiClient wifiClient;
PubSubClient mqttClient(wifiClient);

unsigned long lastPublishAt = 0;
bool homeBDimmed = false;
bool homeBOff = false;
int homeBDimPercent = 50;

void connectWiFi() {
  Serial.print("Connecting to WiFi");
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.println();
  Serial.print("WiFi connected. IP: ");
  Serial.println(WiFi.localIP());
}

void publishAlert(const String& level, const String& message, int totalWatts) {
  String payload = "{";
  payload += "\"deviceId\":\"" + String(DEVICE_ID) + "\",";
  payload += "\"level\":\"" + level + "\",";
  payload += "\"message\":\"" + message + "\",";
  payload += "\"totalWatts\":" + String(totalWatts) + ",";
  payload += "\"criticalLimitWatts\":" + String(CRITICAL_LIMIT_WATTS) + ",";
  payload += "\"timestampMs\":" + String(millis());
  payload += "}";
  mqttClient.publish(ALERT_TOPIC, payload.c_str(), true);
}

void handleCommand(char* topic, byte* payload, unsigned int length) {
  String command;
  for (unsigned int i = 0; i < length; i++) {
    command += (char)payload[i];
  }

  Serial.print("Command received on ");
  Serial.print(topic);
  Serial.print(": ");
  Serial.println(command);

  // The Python Decision Agent sends compact command strings to keep firmware light.
  if (command.indexOf("DIM_HOME_B") >= 0) {
    homeBDimmed = true;
    homeBOff = false;
    homeBDimPercent = 50;
    publishAlert("INFO", "Home B non-essential lights dimmed by AI", 0);
  } else if (command.indexOf("TURN_OFF_HOME_B") >= 0) {
    homeBDimmed = false;
    homeBOff = true;
    publishAlert("INFO", "Home B non-essential lights turned off by AI", 0);
  } else if (command.indexOf("RESTORE_HOME_B") >= 0) {
    homeBDimmed = false;
    homeBOff = false;
    publishAlert("INFO", "Home B restored to normal load", 0);
  }
}

void connectMqtt() {
  mqttClient.setServer(MQTT_BROKER, MQTT_PORT);
  mqttClient.setCallback(handleCommand);

  while (!mqttClient.connected()) {
    Serial.print("Connecting to MQTT broker...");
    if (mqttClient.connect(DEVICE_ID)) {
      Serial.println("connected");
      mqttClient.subscribe(COMMAND_TOPIC);
      publishAlert("INFO", "ESP32 grid simulator online", 0);
    } else {
      Serial.print("failed, rc=");
      Serial.print(mqttClient.state());
      Serial.println(" retrying in 2 seconds");
      delay(2000);
    }
  }
}

int randomWatts(int minWatts, int maxWatts) {
  return random(minWatts, maxWatts + 1);
}

void publishTelemetry() {
  int homeA = randomWatts(350, 900);
  int homeBRaw = randomWatts(250, 700);
  int chargingStation = randomWatts(500, 1400);
  int homeB = homeBRaw;

  if (homeBOff) {
    homeB = 0;
  } else if (homeBDimmed) {
    homeB = (homeBRaw * homeBDimPercent) / 100;
  }

  int savedWatts = homeBRaw - homeB;
  int totalWatts = homeA + homeB + chargingStation;

  String payload = "{";
  payload += "\"deviceId\":\"" + String(DEVICE_ID) + "\",";
  payload += "\"homeA\":" + String(homeA) + ",";
  payload += "\"homeB\":" + String(homeB) + ",";
  payload += "\"homeBRaw\":" + String(homeBRaw) + ",";
  payload += "\"chargingStation\":" + String(chargingStation) + ",";
  payload += "\"savedWatts\":" + String(savedWatts) + ",";
  payload += "\"totalWatts\":" + String(totalWatts) + ",";
  payload += "\"criticalLimitWatts\":" + String(CRITICAL_LIMIT_WATTS) + ",";
  payload += "\"homeBMode\":\"";
  payload += String(homeBOff ? "OFF" : (homeBDimmed ? "DIMMED" : "NORMAL"));
  payload += "\",";
  payload += "\"timestampMs\":" + String(millis());
  payload += "}";

  mqttClient.publish(TELEMETRY_TOPIC, payload.c_str());
  Serial.println(payload);

  if (totalWatts > CRITICAL_LIMIT_WATTS) {
    publishAlert("OVERLOAD", "Critical grid load exceeded", totalWatts);
  }
}

void setup() {
  Serial.begin(115200);
  delay(500);
  randomSeed(esp_random());
  connectWiFi();
  connectMqtt();
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) {
    connectWiFi();
  }
  if (!mqttClient.connected()) {
    connectMqtt();
  }

  mqttClient.loop();

  if (millis() - lastPublishAt >= PUBLISH_INTERVAL_MS) {
    lastPublishAt = millis();
    publishTelemetry();
  }
}
