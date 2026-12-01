#ifndef CONFIG_H
#define CONFIG_H

#include <stdint.h>

// Copy secrets.example.h to secrets.h for full-mode integration.
#if __has_include("secrets.h")
#include "secrets.h"
#else
#define WIFI_SSID "YOUR_WIFI"
#define WIFI_PASSWORD "YOUR_PASSWORD"
#define MQTT_BROKER "192.168.1.100"
#endif
#ifndef MQTT_PORT
#define MQTT_PORT 1883
#endif
#ifndef MQTT_USERNAME
#define MQTT_USERNAME ""
#endif
#ifndef MQTT_PASSWORD
#define MQTT_PASSWORD ""
#endif
#define MQTT_CLIENT_ID "ESP32_LOCKER_01"
#define MQTT_CONTRACT_REVISION "shared-v1"
// Explicit opt-in via the locker_gateway_compat PlatformIO environment only.
#ifndef MQTT_LEGACY_COMPAT
#define MQTT_LEGACY_COMPAT 0
#endif
#define LOCKER_ID "01"
#define MQTT_KEEPALIVE_S 15
#define MQTT_STATUS_MS 5000UL
#define MQTT_PACKET_BYTES 1024
#define MQTT_COMMAND_TTL_MAX_MS 10000UL
#define MQTT_COMMAND_CACHE_SIZE 32
#define MQTT_OUTBOX_SIZE 16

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
#ifndef SENSOR_INTERVAL
#define SENSOR_INTERVAL 1000
#endif
#define I2C_TIMEOUT_MS 20
#define MOTION_SAMPLE_MS 20UL
#define WEIGHT_SAMPLE_MS 100UL
constexpr float WEIGHT_EMPTY_KG = 0.020f;
constexpr float WEIGHT_LOADED_KG = 0.050f;
constexpr float WEIGHT_STEP_KG = 0.100f;
constexpr unsigned WEIGHT_AVERAGE_SAMPLES = 10;
constexpr unsigned WEIGHT_CONFIRM_SAMPLES = 2;
static_assert(WEIGHT_EMPTY_KG < WEIGHT_LOADED_KG && WEIGHT_AVERAGE_SAMPLES > 0 &&
              WEIGHT_CONFIRM_SAMPLES > 0, "Invalid HX711 filter configuration");
#define TEMPERATURE_SAMPLE_MS 1000UL
#define MOTION_MAX_AGE_MS 100UL
#define WEIGHT_MAX_AGE_MS 500UL
#define TEMPERATURE_MAX_AGE_MS 2500UL

// Experimental local-alert settings; validate on the installed locker.
#define MOTION_BASELINE_MS 2000UL
#define MOTION_BASELINE_MIN_SAMPLES 50
#define MOTION_STATIONARY_GYRO 0.15f
#define MOTION_BASELINE_TOLERANCE 0.3f
#define MOTION_BASELINE_MIN_MAGNITUDE 5.0f
#define MOTION_BASELINE_MAX_MAGNITUDE 15.0f
#define DYNAMIC_ACCEL_THRESHOLD 2.0f
#define GRAVITY_FILTER_TAU_MS 250.0f
#define SHAKE_WINDOW_MS 2000UL
#define SHAKE_SUBWINDOW_MS 500UL
#define SHAKE_SUBWINDOW_COUNT 4
#define SHAKE_MIN_ABNORMAL_SAMPLES 5
#define SHAKE_MIN_ABNORMAL_WINDOWS 3
#define SHAKE_MIN_VALID_SAMPLES 15
#define SHAKE_RECOVERY_ACCEL 1.0f
#define SHAKE_RECOVERY_GYRO 0.75f
#define SHAKE_RECOVERY_MS 2000UL
#ifndef ENABLE_ORIENTATION_ALERTS
#define ENABLE_ORIENTATION_ALERTS 0
#endif
#ifndef MOTION_SAMPLE_DIAGNOSTICS
#define MOTION_SAMPLE_DIAGNOSTICS 0
#endif
#define ACCEL_DEVIATION_RESET 1.5f
#define GYRO_ALERT_THRESHOLD 1.5f
#define ORIENTATION_THRESHOLD_DEG 20.0f
#define ORIENTATION_RESET_DEG 10.0f
#define ORIENTATION_CONFIRM_MS 1000UL
#define MOTION_ALERT_RESET_MS 300UL
#define TEMPERATURE_ALERT_C 45.0f
#define TEMPERATURE_HYSTERESIS_C 2.0f
#define TEMPERATURE_CONFIRM_MS 5000UL
#ifndef ENABLE_WEIGHT_ALERTS
#define ENABLE_WEIGHT_ALERTS 0
#endif
#define WEIGHT_CHANGE_THRESHOLD_KG 0.05f
#define WEIGHT_CHANGE_RESET_KG 0.025f
#define ALERT_BEEP_DURATION_MS 1000UL
#define ALERT_BEEP_ON_MS 150UL
#define ALERT_BEEP_OFF_MS 150UL
#define ALERT_BEEP_COOLDOWN_MS 10000UL
#define WIFI_RETRY_MS 10000UL
#define MQTT_RETRY_MS 5000UL
#define MQTT_SOCKET_TIMEOUT_S 1
// Optional timestamped timing diagnostics; SENSOR_INTERVAL can be overridden for tests.
#ifndef ACTUATOR_DIAGNOSTICS
#define ACTUATOR_DIAGNOSTICS 0
#endif

// Preliminary HX711 calibration using matched stable plateaus from the latest log.
// Empty: 81 samples, mean 7529.7654. Loaded: 39 samples, mean 10371.2051.
// Reference: 0.600 kg estimated from water volume, without a measured bottle mass.
// Factor is raw counts/kg.
#define HX711_CALIBRATED 1
#ifndef HX711_WEIGHT_DIAGNOSTICS
#define HX711_WEIGHT_DIAGNOSTICS 1
#endif
#define HX711_CALIBRATION_FACTOR 4735.3419f

// User reports the original solenoid_test now operates the relay/solenoid.
// Enable commands only; initialization does not pulse the solenoid.
#define ENABLE_ACTUATORS 1

// Passive buzzer can be tested independently of the solenoid safety gate.
#define ENABLE_BUZZER 1
#define BUZZER_PWM_CHANNEL 0
#define BUZZER_FREQUENCY_HZ 2000
#define BUZZER_TEST_MS 250
#define BUZZER_REMOTE_MIN_MS 100UL
#define BUZZER_REMOTE_MAX_MS 1000UL

// Spring-side mounting: relay OFF (LOW) lets the bolt extend. Energize HIGH to
// retract the bolt while unlocked. GPIO does not report bolt position.
#define SOLENOID_ACTIVE_LEVEL HIGH
#define SOLENOID_INACTIVE_LEVEL LOW
#define SOLENOID_PULSE_MS 500
#ifndef SOLENOID_HOLD_MODE
#define SOLENOID_HOLD_MODE 0
#endif
#if SOLENOID_HOLD_MODE && (!MQTT_LEGACY_COMPAT || !ENABLE_NETWORK)
#error "Power-to-unlock hold requires the Gateway compatibility ACK contract"
#endif
// Existing cooldown. Increase if the installed coil requires a longer rest.
#ifndef SOLENOID_REST_MS
#define SOLENOID_REST_MS 5000UL
#endif
#define SOLENOID_POLARITY_VERIFIED 1

#if ENABLE_ACTUATORS && !SOLENOID_POLARITY_VERIFIED
#error "Confirm relay polarity and safe idle level before enabling actuators"
#endif

#endif
