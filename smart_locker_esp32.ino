
#include <Arduino.h>

#include "config.h"
#include "wifi_manager.h"
#include "sensors.h"
#include "actuators.h"
#include "mqtt_handler.h"

// =====================================
// GLOBAL VARIABLES
// =====================================

unsigned long lastSensorPublish = 0;

// =====================================
// SETUP
// =====================================

void setup() {

    Serial.begin(115200);

    Serial.println("\n========================");
    Serial.println(" SMART LOCKER ESP32");
    Serial.println("========================");

    // Initialize hardware
    initActuators();
    initSensors();

    // Connect network
    connectWiFi();

    // Initialize MQTT
    initMQTT();
    connectMQTT();

    Serial.println("System Ready!");
}

// =====================================
// PUBLISH SENSOR DATA
// =====================================

void publishSensorData() {

    float weight;
    MotionData motion;

    // Load Cell
    if (readWeight(weight)) {
        publishWeight(weight);
    }

    // MPU6050
    if (readMotion(motion)) {
        publishMotion(motion);
    }
}

// =====================================
// MAIN LOOP
// =====================================

void loop() {

    // WiFi reconnection
    if (WiFi.status() != WL_CONNECTED) {

        connectWiFi();
    }

    // MQTT communication
    mqttLoop();

    // Sensor publishing interval
    unsigned long now = millis();

    if (now - lastSensorPublish >= SENSOR_INTERVAL) {

        lastSensorPublish = now;

        publishSensorData();
    }

    // Temperature uses non-blocking conversion
    float temperature;

    if (readTemperature(temperature)) {

        publishTemperature(temperature);
    }

    delay(10);
}
