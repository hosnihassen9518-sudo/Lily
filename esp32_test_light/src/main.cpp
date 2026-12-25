#include <Arduino.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <LittleFS.h>
#include <time.h>

#include "lily_factory_config.h"
#include "lily_usb_identity.h"
#if defined(ARDUINO_XIAO_ESP32C6)
#ifndef XIAO_C6_LED_PIN
#define XIAO_C6_LED_PIN 2
#endif
#undef LED_PIN
#define LED_PIN XIAO_C6_LED_PIN
#endif
#ifndef LILY_ENABLE_SCHEDULES
#define LILY_ENABLE_SCHEDULES 1
#endif
#ifdef LILY_LED_STRIP
#include <Adafruit_NeoPixel.h>
#ifndef LED_COUNT
#define LED_COUNT 5
#endif
Adafruit_NeoPixel strip(LED_COUNT, LED_PIN, NEO_GRB + NEO_KHZ800);
#endif
#include "device_lifecycle.h"
#include "device_message_rules.h"
#include "wifi_transaction.h"
#include "ble_provisioning.h"

static bool storageReady = false;
static const char* SCHEDULES_PATH = "/schedules.json";
static const char* CONFIG_PATH = "/wifi.json";

class BoundedWifiClient : public WiFiClient {
 public:
  int connect(IPAddress ip, uint16_t port) override {
    return WiFiClient::connect(ip, port, 2000);
  }
  int connect(const char* host, uint16_t port) override {
    return WiFiClient::connect(host, port, 2000);
  }
};
BoundedWifiClient wifiClient;
PubSubClient mqtt(wifiClient);

String homeSsid;
String homePassword;
String pairingToken;
bool lightEnabled = false;
int lightBrightness = 100;
int lightR = 255, lightG = 255, lightB = 255;
unsigned long lastHeartbeat = 0;
#if LILY_ENABLE_SCHEDULES
unsigned long lastScheduleCheck = 0;
#endif
unsigned long lastReconnectAttempt = 0;

String topic(const char* suffix) {
  return "devices/" + String(DEVICE_SERIAL) + "/" + suffix;
}

void applyLight() {
#ifdef LILY_LED_STRIP
  // Scale the stored RGB values each time so brightness changes do not lose color.
  const int level = lightEnabled ? lightBrightness : 0;
  strip.fill(strip.Color(lightR * level / 100, lightG * level / 100, lightB * level / 100));
  strip.show();
  Serial.printf("Strip: %s brightness=%d rgb=%d,%d,%d pixels=%d GPIO%d\n",
                lightEnabled ? "ON" : "OFF", lightBrightness, lightR, lightG, lightB, LED_COUNT, LED_PIN);
#else
  digitalWrite(LED_PIN, lightEnabled ? HIGH : LOW);
  Serial.printf("LED GPIO%d: %s\n", LED_PIN, lightEnabled ? "ON" : "OFF");
#endif
}

void updateLight(JsonObjectConst payload) {
  if (payload["enabled"].is<bool>()) lightEnabled = payload["enabled"].as<bool>();
#ifdef LILY_LED_STRIP
  if (payload["brightness"].is<int>()) lightBrightness = constrain(payload["brightness"].as<int>(), 0, 100);
  if (payload["r"].is<int>()) lightR = constrain(payload["r"].as<int>(), 0, 255);
  if (payload["g"].is<int>()) lightG = constrain(payload["g"].as<int>(), 0, 255);
  if (payload["b"].is<int>()) lightB = constrain(payload["b"].as<int>(), 0, 255);
#endif
  applyLight();
}

bool saveConfig(const String& ssid, const String& password) {
  JsonDocument doc;
  doc["ssid"] = ssid;
  doc["password"] = password;

  const char* temporaryPath = "/wifi.tmp";
  File file = LittleFS.open(temporaryPath, "w");
  if (!file) return false;
  const size_t expected = measureJson(doc);
  const size_t written = serializeJson(doc, file);
  file.flush();
  const bool complete = written == expected && file.size() == expected;
  file.close();
  if (!complete || !LittleFS.rename(temporaryPath, CONFIG_PATH)) {
    LittleFS.remove(temporaryPath);
    return false;
  }
  return true;
}

bool loadConfig() {
  if (!LittleFS.exists(CONFIG_PATH)) return false;
  File file = LittleFS.open(CONFIG_PATH, "r");
  if (!file) return false;

  JsonDocument doc;
  auto error = deserializeJson(doc, file);
  file.close();
  if (error) return false;

  homeSsid = doc["ssid"] | "";
  homePassword = doc["password"] | "";
  return homeSsid.length() > 0;
}

bool activateWithBackend() {
  if (pairingToken.length() == 0) return false;

  HTTPClient http;
  String url = "http://" + String(BACKEND_HOST) + ":" +
               String(BACKEND_PORT) + "/api/v1/devices/activate";
  http.setConnectTimeout(5000);
  http.setTimeout(10000);
  http.begin(url);
  http.addHeader("Content-Type", "application/json");

  JsonDocument doc;
  doc["serial_number"] = DEVICE_SERIAL;
  doc["device_secret"] = DEVICE_SECRET;
  doc["pairing_token"] = pairingToken;
  doc["firmware_version"] = FIRMWARE_VERSION;
  doc["device_type_key"] = DEVICE_TYPE_KEY;

  String body;
  serializeJson(doc, body);
  int code = http.POST(body);
  String response=http.getString();
  if(code>=200 && code<300){JsonDocument result;deserializeJson(result,response);setDeviceGeneration(result["generation"]|0);}
  http.end();

  Serial.printf("Activation HTTP %d\n", code);
  return code >= 200 && code < 300;
}

void publishState() {
  if (!mqtt.connected()) return;

  // Keep the same state shape used by V0.6 so the existing UI updates correctly.
  JsonDocument doc;
  if(deviceManagementSupported())doc["generation"]=deviceGeneration();
  if(deviceManagementSupported())doc["generation"]=deviceGeneration();
  JsonObject light = doc["light"].to<JsonObject>();
  light["enabled"] = lightEnabled;
  light["brightness"] = lightBrightness;
  light["r"] = lightR;
  light["g"] = lightG;
  light["b"] = lightB;

  String payload;
  serializeJson(doc, payload);
  mqtt.publish(topic("state").c_str(), payload.c_str(), false);
}

void publishHeartbeat() {
  if (!mqtt.connected()) return;

  JsonDocument doc;
  if(deviceManagementSupported())doc["generation"]=deviceGeneration();
  doc["wifi_rssi"] = WiFi.RSSI();
  doc["free_heap"] = ESP.getFreeHeap();
  doc["free_storage"] =
      LittleFS.totalBytes() > LittleFS.usedBytes()
          ? LittleFS.totalBytes() - LittleFS.usedBytes()
          : 0;
  doc["firmware"] = FIRMWARE_VERSION;

  String payload;
  serializeJson(doc, payload);
  mqtt.publish(topic("heartbeat").c_str(), payload.c_str(), false);
}

void handleCommand(const JsonDocument& doc) {
  if(deviceRuntimeReady() && String(doc["type"] | "")=="status_request"){publishState();publishHeartbeat();return;}
  if(!deviceRuntimeReady())return;
  const String type = doc["type"] | "";

  // Existing V0.6 DeviceCard/DeviceScreen sends this form through /devices/{id}/light.
  if (type == "light") {
    updateLight(doc["payload"].as<JsonObjectConst>());
    publishState();
    return;
  }

  // Also accept the generic power command for future capability-only widgets.
  if (type == "power") {
    JsonObjectConst payload = doc["payload"];
    if (!payload["enabled"].isNull()) {
      lightEnabled = payload["enabled"].as<bool>();
      applyLight();
      publishState();
    }
  }
}

void mqttCallback(char* rawTopic, byte* payload, unsigned int length) {
  const String incomingTopic(rawTopic);
#if LILY_ENABLE_SCHEDULES
  if (incomingTopic != topic("command") && incomingTopic != topic("schedule")) return;
#else
  if (incomingTopic != topic("command")) return;
#endif

  String incoming;
  incoming.reserve(length);
  for (unsigned int i = 0; i < length; i++) incoming += (char)payload[i];

  JsonDocument doc;
  if (!deserializeJson(doc, incoming) && acceptDeviceMessage(deviceRuntimeReady(),deviceManagementSupported(),deviceGeneration(),doc["generation"].is<int>() ? doc["generation"].as<int>() : -1)) {
#if LILY_ENABLE_SCHEDULES
    if (incomingTopic == topic("schedule")) {
      if (!doc["schedules"].is<JsonArray>()) return;
      File file = LittleFS.open("/schedules.tmp", "w");
      if (!file) return;
      const size_t expected = measureJson(doc);
      const size_t written = serializeJson(doc, file); file.flush();
      const bool complete = written == expected && file.size() == expected; file.close();
      if (complete) LittleFS.rename("/schedules.tmp", SCHEDULES_PATH);
      else LittleFS.remove("/schedules.tmp");
      Serial.println("Schedules received");
      return;
    }
#endif
    Serial.println("MQTT command received");
    handleCommand(doc);
  }
}

bool connectMqtt() {
  if(!deviceRuntimeReady())return false;
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setCallback(mqttCallback);
  mqtt.setBufferSize(4096);
  mqtt.setSocketTimeout(2);

  const String clientId = "lily-" + String(DEVICE_SERIAL);
  const String statusTopic = topic("status");
  JsonDocument status;status["status"]="offline";
  if(deviceManagementSupported())status["generation"]=deviceGeneration();
  String offline;serializeJson(status,offline);
  status["status"]="online";String online;serializeJson(status,online);

  const bool ok = mqtt.connect(
      clientId.c_str(),
      statusTopic.c_str(),
      1,
      true,
      offline.c_str());
  if (!ok) {
    Serial.printf("MQTT connection failed rc=%d\n", mqtt.state());
    return false;
  }

  mqtt.subscribe(topic("command").c_str(), 1);
#if LILY_ENABLE_SCHEDULES
  mqtt.subscribe(topic("schedule").c_str(), 1);
#endif
  mqtt.publish(statusTopic.c_str(), online.c_str(), true);
  publishState();
  publishHeartbeat();
  Serial.println("MQTT connected");
  return true;
}

#if LILY_ENABLE_SCHEDULES
String executedMinuteKey = "";
String executedScheduleIds = "";

void applyScheduleAction(JsonObjectConst action) {
  if (!action["light"]["enabled"].is<bool>()) return;
  updateLight(action["light"].as<JsonObjectConst>());
  publishState();
  Serial.println("Scheduled light action executed");
}

bool scheduleContainsToday(JsonArrayConst days, int mondayBasedDay) {
  for (JsonVariantConst day : days) {
    if (day.as<int>() == mondayBasedDay) {
      return true;
    }
  }
  return false;
}

void executeSchedulesIfDue() {
  if (!deviceRuntimeReady() || !LittleFS.exists(SCHEDULES_PATH)) return;

  struct tm timeinfo;
  if (!getLocalTime(&timeinfo, 50)) return;

  // Backend uses Monday=0 ... Sunday=6.
  int mondayBasedDay = (timeinfo.tm_wday + 6) % 7;

  char currentTime[6];
  snprintf(
      currentTime,
      sizeof(currentTime),
      "%02d:%02d",
      timeinfo.tm_hour,
      timeinfo.tm_min);

  char minuteKey[20];
  snprintf(
      minuteKey,
      sizeof(minuteKey),
      "%04d-%02d-%02d %02d:%02d",
      timeinfo.tm_year + 1900,
      timeinfo.tm_mon + 1,
      timeinfo.tm_mday,
      timeinfo.tm_hour,
      timeinfo.tm_min);

  if (executedMinuteKey != minuteKey) {
    executedMinuteKey = minuteKey;
    executedScheduleIds = "";
  }

  File file = LittleFS.open(SCHEDULES_PATH, "r");
  if (!file) return;

  JsonDocument doc;
  auto error = deserializeJson(doc, file);
  file.close();

  if (error || !acceptDeviceMessage(deviceRuntimeReady(),deviceManagementSupported(),deviceGeneration(),doc["generation"].is<int>() ? doc["generation"].as<int>() : -1)) return;

  JsonArrayConst schedules = doc["schedules"].as<JsonArrayConst>();

  for (JsonObjectConst schedule : schedules) {
    int scheduleId = schedule["id"] | -1;
    String scheduledTime = schedule["time"] | "";

    if (scheduledTime.length() >= 5) {
      scheduledTime = scheduledTime.substring(0, 5);
    }

    JsonArrayConst days = schedule["days"].as<JsonArrayConst>();

    if (scheduledTime != currentTime) continue;
    if (!scheduleContainsToday(days, mondayBasedDay)) continue;

    String marker = "|" + String(scheduleId) + "|";
    if (executedScheduleIds.indexOf(marker) >= 0) continue;

    JsonObjectConst action = schedule["action"].as<JsonObjectConst>();
    applyScheduleAction(action);

    executedScheduleIds += marker;
  }
}

void initializeScheduleClock() {
  configTzTime("CET-1CEST,M3.5.0,M10.5.0/3", "pool.ntp.org", "time.google.com");
}

#endif

bool provisionOverBle(const BleWifiRequest& request, String& detail) {
  const String previousSsid = homeSsid;
  const String previousPassword = homePassword;
  bleProvisionStatus(request.requestId, "connecting_wifi");
  mqtt.disconnect();
  WiFi.mode(WIFI_STA);
  WiFi.disconnect(false, false);
  delay(100);
  WiFi.begin(request.ssid.c_str(), request.password.c_str());
  const unsigned long started = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - started < 20000) delay(100);
  if (WiFi.status() != WL_CONNECTED) {
    detail = "Could not connect to Wi-Fi. Check the name/password and use a 2.4 GHz network.";
  } else {
    bleProvisionStatus(request.requestId, "activating");
    pairingToken = request.token;
    const bool activated = request.command=="update_wifi" ? confirmWifiConnection() : activateWithBackend();
    pairingToken = "";
    if (activated) {
      if (saveConfig(request.ssid, request.password)) {
#if LILY_ENABLE_SCHEDULES
        initializeScheduleClock();
#endif
        homeSsid = request.ssid;
        homePassword = request.password;
        Serial.printf("Lily Wi-Fi connected: %s\n", WiFi.localIP().toString().c_str());
        // MQTT connection happens in loop(), after success has been reported.
        return true;
      }
      detail = "Backend registered Lily, but Wi-Fi settings could not be saved. Check flash storage and retry setup.";
    } else {
      detail = "Wi-Fi connected, but backend activation failed. Check the firmware server address and device inventory credentials.";
    }
  }
  WiFi.disconnect(false, false);
  if (!previousSsid.isEmpty()) WiFi.begin(previousSsid.c_str(), previousPassword.c_str());
  else WiFi.mode(WIFI_OFF);
  return false;
}

void connectStoredWifi() {
  if (homeSsid.isEmpty()) return;

  WiFi.mode(WIFI_STA);
  WiFi.begin(homeSsid.c_str(), homePassword.c_str());
  Serial.printf("Connecting to %s", homeSsid.c_str());

  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - start < 15000) {
    delay(300);
    Serial.print(".");
  }
  Serial.println();

  if (WiFi.status() == WL_CONNECTED) {
    Serial.printf("LAN IP: %s\n", WiFi.localIP().toString().c_str());
  } else {
    Serial.println("Stored Wi-Fi connection failed; BLE setup will be available.");
  }
}

void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.printf("Lily boot: serial=%s reset_reason=%d / heap=%lu / firmware=%s\n", DEVICE_SERIAL, (int)esp_reset_reason(), (unsigned long)ESP.getFreeHeap(), FIRMWARE_VERSION);

#ifdef LILY_LED_STRIP
  strip.begin();
#else
  pinMode(LED_PIN, OUTPUT);
#endif
  lightEnabled = false;
  applyLight();

  storageReady = LittleFS.begin(true);
  if (!storageReady) Serial.println("LittleFS mount failed");
  beginDeviceLifecycle([](){
    lightEnabled=false;applyLight();homeSsid="";homePassword="";pairingToken="";
    const char* files[]={"/wifi.json","/wifi.tmp",SCHEDULES_PATH,"/schedules.tmp"};
    for(auto path:files)if(LittleFS.exists(path) && !LittleFS.remove(path))return false;
    return true;
  });
  if(!deviceResetPending())loadConfig();

  WiFi.mode(WIFI_OFF);
  connectStoredWifi();
#if LILY_ENABLE_SCHEDULES
  initializeScheduleClock();
#endif
  if(WiFi.status()!=WL_CONNECTED){WiFi.disconnect(false,false);WiFi.mode(WIFI_OFF);}
  beginBleProvisioning(!homeSsid.isEmpty(), provisionOverBle);
  if (storageReady) Serial.printf("Lily identity: serial=%s\n", DEVICE_SERIAL);
  // Saved Wi-Fi runs normally; new credentials are received over BLE.

}

void loop() {
#if defined(ARDUINO_XIAO_ESP32C3) || defined(ARDUINO_XIAO_ESP32C6)
  if (storageReady) pollLilyUsbIdentity();
#endif
  pollDeviceLifecycle();
  pollBleProvisioning();

  if (WiFi.status() == WL_CONNECTED) {
    if (!mqtt.connected() && millis() - lastReconnectAttempt > 5000) {
      connectMqtt();
      lastReconnectAttempt = millis();
    }

    if(deviceRuntimeReady())mqtt.loop();
#if LILY_ENABLE_SCHEDULES
    if (millis() - lastScheduleCheck >= 1000) {
      lastScheduleCheck = millis();
      executeSchedulesIfDue();
    }
#endif

    if (millis() - lastHeartbeat > LILY_HEARTBEAT_MS) {
      lastHeartbeat = millis();
      publishHeartbeat();
    }
  }

  delay(5);
}
