#ifndef MQTT_HANDLER_H
#define MQTT_HANDLER_H

#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>

#include "config.h"
#include "actuators.h"
#include "sensors.h"

inline WiFiClient wifiClient;
inline PubSubClient mqttClient(wifiClient);

// =====================================
// PUBLISH JSON
// =====================================

inline void publishJSON(
    const char* topic,
    JsonDocument &doc
) {

    char buffer[256];

    size_t length = serializeJson(
        doc,
        buffer,
        sizeof(buffer)
    );

    mqttClient.publish(
        topic,
        (const uint8_t*)buffer,
        length
    );
}

// =====================================
// PUBLISH WEIGHT
// =====================================

inline void publishWeight(float weight) {

    JsonDocument doc;

    doc["device_id"] = MQTT_CLIENT_ID;
    doc["weight_kg"] = weight;
    doc["timestamp"] = millis();

    publishJSON(TOPIC_WEIGHT, doc);
}

// =====================================
// PUBLISH MOTION
// =====================================

inline void publishMotion(MotionData data) {

    JsonDocument doc;

    doc["device_id"] = MQTT_CLIENT_ID;

    doc["ax"] = data.ax;
    doc["ay"] = data.ay;
    doc["az"] = data.az;

    doc["magnitude"] = data.magnitude;
    doc["vibration_score"] = data.vibration;

    doc["timestamp"] = millis();

    publishJSON(TOPIC_MOTION, doc);
}

// =====================================
// PUBLISH TEMPERATURE
// =====================================

inline void publishTemperature(float temperature) {

    JsonDocument doc;

    doc["device_id"] = MQTT_CLIENT_ID;
    doc["temperature_c"] = temperature;
    doc["timestamp"] = millis();

    publishJSON(TOPIC_TEMPERATURE, doc);
}

// =====================================
// MQTT COMMAND CALLBACK
// =====================================

inline void mqttCallback(
    char* topic,
    byte* payload,
    unsigned int length
) {

    if (strcmp(topic, TOPIC_COMMAND) != 0) return;
    JsonDocument doc;

    DeserializationError error =
        deserializeJson(doc, payload, length);

    if (error) {
        Serial.println("Invalid MQTT JSON");
        return;
    }

    const char* action = doc["action"];

    if (action == nullptr) return;

    String command = action;

    if (command == "unlock") {

#if ENABLE_ACTUATORS
        unlockLocker();

        mqttClient.publish(
            TOPIC_STATUS,
            "{\"status\":\"unlock_commanded\"}"
        );
#else
        Serial.println("MQTT unlock ignored: solenoid disabled");
#endif
    }

    else if (command == "lock") {

#if ENABLE_ACTUATORS
        lockLocker();

        mqttClient.publish(
            TOPIC_STATUS,
            "{\"status\":\"lock_commanded\"}"
        );
#else
        Serial.println("MQTT lock ignored: solenoid disabled");
#endif
    }

    else if (command == "buzzer") {

        const char* state = doc["state"];

        if (state == nullptr) return;

        if (strcmp(state, "on") == 0) {

            buzzerOn();

        } else if (strcmp(state, "off") == 0) {

            buzzerOff();
        }
    }
}

// =====================================
// MQTT INITIALIZATION
// =====================================

inline void initMQTT() {

    mqttClient.setServer(
        MQTT_BROKER,
        MQTT_PORT
    );

    mqttClient.setCallback(mqttCallback);

    mqttClient.setBufferSize(512);
}

// =====================================
// MQTT CONNECTION
// =====================================

inline void connectMQTT() {

    while (!mqttClient.connected()) {

        Serial.println("Connecting to MQTT...");

        if (mqttClient.connect(MQTT_CLIENT_ID)) {

            Serial.println("MQTT Connected");

            mqttClient.subscribe(TOPIC_COMMAND);

            mqttClient.publish(
                TOPIC_STATUS,
                "{\"status\":\"online\"}"
            );

        } else {

            Serial.print("MQTT Error: ");
            Serial.println(mqttClient.state());

            delay(3000);
        }
    }
}

// =====================================
// MQTT LOOP
// =====================================

inline void mqttLoop() {

    if (!mqttClient.connected()) {
        connectMQTT();
    }

    mqttClient.loop();
}

#endif
