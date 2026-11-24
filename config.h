
#ifndef CONFIG_H
#define CONFIG_H

// WiFi
#define WIFI_SSID "YOUR_WIFI"
#define WIFI_PASSWORD "YOUR_PASSWORD"

// MQTT Broker (Raspberry Pi IP)
#define MQTT_BROKER "192.168.1.100"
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
#define HX711_DOUT 34
#define HX711_SCK 25

// GPIO: MPU6050
#define MPU_SDA 21
#define MPU_SCL 22

// GPIO: DS18B20
#define TEMP_PIN 4

// GPIO: Actuators
#define SOLENOID_PIN 26
#define BUZZER_PIN 27

// Sensor settings
#define SENSOR_INTERVAL 1000

// HX711 calibration
#define HX711_CALIBRATION_FACTOR 1000.0f

#endif
