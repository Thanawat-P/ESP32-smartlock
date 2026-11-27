#include <Arduino.h>

#include "config.h"
#include "sensors.h"
#include "actuators.h"
#if ENABLE_NETWORK
#include "wifi_manager.h"
#include "mqtt_handler.h"
#endif

// =====================================
// GLOBAL VARIABLES
// =====================================

unsigned long lastSensorPublish = 0;

void printTestCommands() {
    Serial.println("Serial tests: type one letter, then Enter:");
    Serial.printf("  b = buzzer beep (%u ms)\n", static_cast<unsigned>(BUZZER_TEST_MS));
    Serial.printf("  s = solenoid pulse (%u ms; requires hardware validation)\n",
                  static_cast<unsigned>(SOLENOID_PULSE_MS));
    Serial.println("  x = buzzer off / relay inactive (if enabled)");
    Serial.println("  h = show this help");
}

void handleTestCommands() {
    // Accept one command per line; do not interpret letters inside words.
    static char command = 0;
    static bool invalidLine = false;

    while (Serial.available()) {
        const char input = Serial.read();
        if (input == '\r' || input == '\n') {
            if (invalidLine) {
                Serial.println("Invalid command: use b, s, x or h, then Enter");
            } else {
                switch (command) {
                    case 'b': testBuzzer(); break;
                    case 's': unlockLocker(); break;
                    case 'x': buzzerOff(); lockLocker(); break;
                    case 'h': printTestCommands(); break;
                    case 0: break;  // Empty line / second half of CRLF.
                    default:
                        Serial.println("Unknown command: use b, s, x or h");
                }
            }
            command = 0;
            invalidLine = false;
        } else if (input != ' ' && input != '\t') {
            if (command != 0) {
                invalidLine = true;
            } else {
                command = input;
            }
        }
    }
}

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

#if ENABLE_NETWORK
    // Connect network
    connectWiFi();

    // Initialize MQTT
    initMQTT();
    connectMQTT();
#else
    Serial.println("OFFLINE locker test: Wi-Fi/MQTT disabled");
#endif

    Serial.println("System Ready!");
    printTestCommands();
}

// =====================================
// PUBLISH SENSOR DATA
// =====================================

#if ENABLE_NETWORK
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
#else
void printSensorData() {
    Serial.printf("\n--- Sensors: %lu ms ---\n", millis());

    // Raw counts only: no calibration or kilogram conversion in this test.
    if (scale.is_ready()) {
        Serial.printf("HX711 raw: %ld counts (not kg)\n", scale.read());
    } else {
        Serial.println("HX711 not ready - check wiring/power");
    }

    MotionData motion;
    if (readMotion(motion)) {
        Serial.printf("Accel (m/s^2): X=%.2f Y=%.2f Z=%.2f\n",
                      motion.ax, motion.ay, motion.az);
        Serial.printf("Gyro (rad/s): X=%.2f Y=%.2f Z=%.2f\n",
                      motion.gx, motion.gy, motion.gz);
    } else {
        Serial.println("MPU6050 not initialized - check wiring/power");
    }

    float temperature;
    if (readTemperature(temperature)) {
        Serial.printf("Temperature: %.2f C\n", temperature);
    } else {
        Serial.println("DS18B20 conversion pending or sensor disconnected");
    }
}
#endif

// =====================================
// MAIN LOOP
// =====================================

void loop() {

    handleTestCommands();

#if ENABLE_NETWORK
    // WiFi reconnection
    if (WiFi.status() != WL_CONNECTED) {

        connectWiFi();
    }

    // MQTT communication
    mqttLoop();
#endif

    // Sensor publishing interval
    unsigned long now = millis();

    if (now - lastSensorPublish >= SENSOR_INTERVAL) {

        lastSensorPublish = now;

#if ENABLE_NETWORK
        publishSensorData();
#else
        printSensorData();
#endif
    }

#if ENABLE_NETWORK
    // Temperature uses non-blocking conversion
    float temperature;

    if (readTemperature(temperature)) {

        publishTemperature(temperature);
    }
#endif

    delay(10);
}
