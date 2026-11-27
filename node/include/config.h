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

// Selected by PlatformIO: locker_full=1, offline_locker_full=0.
// Switch environments instead of editing this fallback.
#ifndef ENABLE_NETWORK
#define ENABLE_NETWORK 1
#endif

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

// DOIT ESP32 DevKit V1 (ESP-WROOM-32) GPIO mapping.
// GPIO: HX711
#define HX711_DOUT 32
#define HX711_SCK  33

// GPIO: MPU6050
#define MPU_SDA 21
#define MPU_SCL 22

// GPIO: DS18B20
#define TEMP_PIN 25

// GPIO: Actuators
#define SOLENOID_PIN 27
#define BUZZER_PIN 26

// Sensor settings
#define SENSOR_INTERVAL 1000

// HX711 calibration
// Set both from a real calibration; factor is signed raw counts per kg.
#define HX711_CALIBRATED 0
#define HX711_ZERO_OFFSET 0L
#define HX711_CALIBRATION_FACTOR 1.0f

// User reports the original solenoid_test now operates the relay/solenoid.
// Enable commands only; initialization does not pulse the solenoid.
#define ENABLE_ACTUATORS 1

// Passive buzzer can be tested independently of the solenoid safety gate.
#define ENABLE_BUZZER 1
#define BUZZER_PWM_CHANNEL 0
#define BUZZER_FREQUENCY_HZ 2000
#define BUZZER_TEST_MS 250

// Retain the levels from the original relay test reported working by the user:
// HIGH for a 500 ms pulse, LOW for idle. No lock-state feedback is available.
#define SOLENOID_ACTIVE_LEVEL HIGH
#define SOLENOID_INACTIVE_LEVEL LOW
#define SOLENOID_PULSE_MS 500
#define SOLENOID_POLARITY_VERIFIED 1

#if ENABLE_ACTUATORS && !SOLENOID_POLARITY_VERIFIED
#error "Confirm relay polarity and safe idle level before enabling actuators"
#endif

#endif
