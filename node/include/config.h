#ifndef CONFIG_H
#define CONFIG_H

// Copy secrets.example.h to secrets.h for full-mode integration.
#if __has_include("secrets.h")
#include "secrets.h"
#else
#define WIFI_SSID "YOUR_WIFI"
#define WIFI_PASSWORD "YOUR_PASSWORD"
#define MQTT_BROKER "192.168.1.100"
#endif
#define MQTT_PORT 1883
#define MQTT_CLIENT_ID "ESP32_LOCKER_01"

// =====================================
// NODE -> GATEWAY (PUBLISH)
// =====================================

#define TOPIC_WEIGHT       "locker/01/weight"
#define TOPIC_TEMPERATURE  "locker/01/temperature"
#define TOPIC_MOTION       "locker/01/motion"
#define TOPIC_STATUS       "locker/01/status"
#define TOPIC_ALERT        "locker/01/alert"
#define TOPIC_ACK          "locker/01/ack"

// =====================================
// GATEWAY -> NODE (PUBLISH)
// =====================================

#define TOPIC_COMMAND      "locker/01/command"

// GPIO: HX711
#define HX711_DOUT 4
#define HX711_SCK 5

// Remaining pin assignments are provisional; verify before wiring.
// GPIO: MPU6050
#define MPU_SDA 17
#define MPU_SCL 18

// GPIO: DS18B20
#define TEMP_PIN 9

// GPIO: Actuators
#define SOLENOID_PIN 8
#define BUZZER_PIN 7

// Sensor settings
#define SENSOR_INTERVAL 1000

// HX711 calibration
// Set both from a real calibration; factor is signed raw counts per kg.
#define HX711_CALIBRATED 0
#define HX711_ZERO_OFFSET 0L
#define HX711_CALIBRATION_FACTOR 1.0f

// Keep disabled until driver, active polarity, and safe lock behavior are tested.
#define ENABLE_ACTUATORS 0

#endif
