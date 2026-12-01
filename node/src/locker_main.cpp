#include <Arduino.h>

#include "config.h"
#include "sensors.h"
#include "actuators.h"
#include "alert_manager.h"
#if ENABLE_NETWORK
#include "wifi_manager.h"
#include "mqtt_handler.h"
#endif

// =====================================
// GLOBAL VARIABLES
// =====================================

unsigned long lastSensorPublish = 0;
uint32_t lastAuthorizedUnlock = 0;

// Serial diagnostics remain local; online builds queue the shared-v1 MQTT mapping.
const char* dominantAxis(float x, float y, float z) {
    x = fabsf(x); y = fabsf(y); z = fabsf(z);
    if (x == 0 && y == 0 && z == 0) return "none";
    return x >= y && x >= z ? "X" : (y >= z ? "Y" : "Z");
}

void reportLocalAlert(const AlertEvent& event) {
#if ENABLE_NETWORK
    queueMQTTAlert(event); // Capture occurrence now; network I/O is deferred.
#endif
    if (event.type == AlertType::Tamper) {
        // Stop automatic sound before logging clear; manual ownership is preserved.
        if (event.active) beginTamperSound();
        else endTamperSound();
        Serial.printf("{\"event\":\"sustained_shake\",\"state\":\"%s\",\"timestamp\":%lu",
                      event.active ? "active" : "clear", static_cast<unsigned long>(event.timestamp));
        if (event.active) {
            if (event.motion.accelerationReason)
                Serial.printf(",\"accel\":{\"peak\":%.3f,\"threshold\":%.3f}", event.motion.accelPeak, DYNAMIC_ACCEL_THRESHOLD);
            if (event.motion.rotationReason)
                Serial.printf(",\"gyro\":{\"peak\":%.3f,\"threshold\":%.3f}", event.motion.gyroPeak, GYRO_ALERT_THRESHOLD);
        }
        Serial.println("}");
        return;
    }
    Serial.printf("{\"kind\":\"local_alert\",\"event\":\"%s\",\"state\":\"%s\","
                  "\"value\":%.3f,\"threshold\":%.3f,\"unit\":\"%s\",\"timestamp\":%lu",
                  alertName(event.type), event.active ? "active" : "clear",
                  event.value, event.threshold, alertUnit(event.type),
                  static_cast<unsigned long>(event.timestamp));
    if (event.hasMotion) {
        const auto& s = event.motion;
        const auto& m = s.reading;
        const float accel = vectorMagnitude(m.ax, m.ay, m.az);
        const float gyro = vectorMagnitude(m.gx, m.gy, m.gz);
        Serial.printf(",\"mpu\":{\"sample_ms\":%lu,\"sequence\":%lu,"
                      "\"accel_xyz\":[%.3f,%.3f,%.3f],\"gyro_xyz\":[%.3f,%.3f,%.3f],"
                      "\"accel_mag\":%.3f,\"gyro_mag\":%.3f,\"gyro_dominant_axis\":\"%s\",\"baseline_ready\":%s",
                      static_cast<unsigned long>(s.sampleTimestamp), static_cast<unsigned long>(s.sequence),
                      m.ax, m.ay, m.az, m.gx, m.gy, m.gz, accel, gyro,
                      dominantAxis(m.gx, m.gy, m.gz), s.baselineReady ? "true" : "false");
        if (s.baselineReady) {
            const float baseline = vectorMagnitude(s.baselineX, s.baselineY, s.baselineZ);
            Serial.printf(",\"baseline_xyz\":[%.3f,%.3f,%.3f],\"baseline_mag\":%.3f,"
                          "\"delta_accel_xyz\":[%.3f,%.3f,%.3f],\"accel_deviation\":%.3f,"
                          "\"accel_delta_dominant_axis\":\"%s\"",
                          s.baselineX, s.baselineY, s.baselineZ, baseline,
                          m.ax-s.baselineX, m.ay-s.baselineY, m.az-s.baselineZ,
                          fabsf(accel-baseline), dominantAxis(m.ax-s.baselineX, m.ay-s.baselineY, m.az-s.baselineZ));
            if (accel > 0.001f && baseline > 0.001f) {
                float cosine = (m.ax*s.baselineX + m.ay*s.baselineY + m.az*s.baselineZ)/(accel*baseline);
                Serial.printf(",\"angle_deg\":%.3f", acosf(fmaxf(-1.0f, fminf(1.0f, cosine)))*57.29577951308232f);
            } else Serial.print(",\"angle_deg\":null");
        }
        Serial.print("}");
    }
    Serial.println("}");
    if (event.active) requestAlertBeep();
}


void printTestCommands() {
    Serial.println("Serial tests: type one letter, then Enter:");
    Serial.printf("  b = buzzer beep (%u ms)\n", static_cast<unsigned>(BUZZER_TEST_MS));
#if SOLENOID_HOLD_MODE
    Serial.println("  s = unlock hold until x/MQTT lock or detected MQTT disconnect");
#else
    Serial.printf("  s = unlock (up to %u ms), then relay off\n", static_cast<unsigned>(SOLENOID_PULSE_MS));
#endif
    Serial.println("  x = lock (relay off) and stop buzzer");
    Serial.println("  t = tare after confirming the platform is empty and still");
    Serial.println("  h = show this help");
}

void handleTestCommands() {
    // Accept one command per line; do not interpret letters inside words.
    static char command = 0;
    static bool invalidLine = false;

    unsigned budget = 64; // Serial floods must not starve actuator deadlines.
    while (budget-- && Serial.available()) {
        updateActuators();
        const char input = Serial.read();
        if (input == '\r' || input == '\n') {
            if (invalidLine) {
                Serial.println("Invalid command: use b, s, x, t or h, then Enter");
            } else {
                switch (command) {
                    case 'b': testBuzzer(); break;
                    case 's':
                        if (!unlockLocker()) Serial.println("Unlock request ignored: active/pending, resting, or disabled");
                        break;
                    case 'x': stopActuators(); break;
                    case 't':
                        if (solenoidActive || timedActuatorBusy() || alertManager.weightArmed)
                            Serial.println("HX711 tare refused: actuator busy or weight alarm armed");
                        else tareWeight();
                        break;
                    case 'h': printTestCommands(); break;
                    case 0: break;  // Empty line / second half of CRLF.
                    default:
                        Serial.println("Unknown command: use b, s, x, t or h");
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

    // Buffer detailed event snapshots so UART transmission usually runs in background.
    // Serial can still block if the buffer fills; this is not a timing guarantee.
    Serial.setTxBufferSize(2048);
    Serial.begin(115200);

    Serial.println("\n========================");
    Serial.println(" SMART LOCKER ESP32");
    Serial.println("========================");

    // Initialize hardware
    initActuators();
    initSensors();
    initAlertManager(reportLocalAlert);
    Serial.println("Keep MPU6050 stationary for baseline collection (2 s). Weight monitoring requires explicit arming.");

#if ENABLE_NETWORK
    // Configure only; connection attempts are scheduled by loop().
    initMQTT();
    Serial.println("ONLINE locker: network connects in background");
#else
    Serial.println("OFFLINE locker test: Wi-Fi/MQTT disabled");
#endif

    Serial.println("System Ready!");
    printTestCommands();
}

// Reporting consumes the latest valid cache; it never reads sensor hardware.
void reportSensorData() {
    Serial.printf("\n--- Sensors: %lu ms ---\n", millis());
    if (readingUsable(sensorData.weight, millis(), WEIGHT_MAX_AGE_MS, validWeight)) {
        Serial.printf("HX711 Weight: %.3f kg\n", sensorData.weight.value);
#if ENABLE_NETWORK
        publishWeight(sensorData.weight.value);
#endif
    } else if (readingFresh(sensorData.rawWeight, millis(), WEIGHT_MAX_AGE_MS)) {
        Serial.printf("HX711 raw: %ld counts (not kg)\n", sensorData.rawWeight.value);
    } else Serial.println("HX711 unavailable/stale");
    reportWeightDebug();
    updateActuators();

    if (readingUsable(sensorData.motion, millis(), MOTION_MAX_AGE_MS, validMotion)) {
        const auto& m = sensorData.motion.value;
#if ENABLE_NETWORK
        publishMotion(m);
#else
        Serial.printf("Accel (m/s^2): X=%.2f Y=%.2f Z=%.2f\n", m.ax, m.ay, m.az);
        Serial.printf("Gyro (rad/s): X=%.2f Y=%.2f Z=%.2f\n", m.gx, m.gy, m.gz);
#endif
    } else Serial.println("MPU6050 unavailable/stale");
    updateActuators();
    if (readingUsable(sensorData.temperature, millis(), TEMPERATURE_MAX_AGE_MS, validTemperature)) {
        Serial.printf("Temperature: %.2f C\n", sensorData.temperature.value);
#if ENABLE_NETWORK
        publishTemperature(sensorData.temperature.value);
#endif
    } else Serial.println("DS18B20 pending/unavailable/stale");
    updateActuators();
    Serial.printf("Motion Data: %s\n", readingFresh(sensorData.motion,millis(),MOTION_MAX_AGE_MS) && validMotion(sensorData.motion.value)
                  ? (alertManager.gravityReady ? "fresh" : "baseline/filter pending") : "invalid/stale");
    Serial.printf("Dynamic Acceleration: %.3f m/s^2\nGyro Magnitude: %.3f rad/s\nMotion Window: %u/%u abnormal\nMotion Coverage: %u/%u sufficient\nTamper State: %s\n",
                  alertManager.dynamicMagnitude, alertManager.gyroMagnitude,
                  alertManager.abnormalWindows, unsigned(SHAKE_SUBWINDOW_COUNT),
                  alertManager.coveredWindows, unsigned(SHAKE_SUBWINDOW_COUNT),
                  alertManager.tamperState == TamperState::Normal ? "NORMAL" :
                  (alertManager.tamperState == TamperState::Active ? "ACTIVE" : "RECOVERY"));
    Serial.printf("Motion baseline: %s; max sampling gap: %lu ms\n",
                  alertManager.baselineReady ? "ready" : "collecting",
                  static_cast<unsigned long>(motionMaxGapMs));
}

// =====================================
// MAIN LOOP
// =====================================

void loop() {

    updateActuators();
    handleTestCommands();
    updateActuators();
#if ENABLE_NETWORK
    serviceMQTTActuatorEvents();
#endif
    pollSensors(updateActuators);
    const bool authorizedAccess = solenoidPending || solenoidActive ||
                                  unlockRequestSequence != lastAuthorizedUnlock;
    lastAuthorizedUnlock = unlockRequestSequence;
    alertManager.update(sensorData, millis(), authorizedAccess, &sensorData.fastWeight);
#if MOTION_SAMPLE_DIAGNOSTICS
    static uint32_t diagnosticSequence=0;
    if (sensorData.motion.sequence != diagnosticSequence) {
        diagnosticSequence=sensorData.motion.sequence;
        if (readingFresh(sensorData.motion, millis(), MOTION_MAX_AGE_MS) && validMotion(sensorData.motion.value))
            Serial.printf("[motion %lu] dynamic=%.3f gyro=%.3f\n", millis(), alertManager.dynamicMagnitude, alertManager.gyroMagnitude);
        else Serial.println("[motion] invalid/stale");
    }
#endif
    updateActuators();

#if ENABLE_NETWORK
    checkMQTTSensorHealth(); // Observe acquisition/alert transitions before synchronous network calls.
    // MQTT stays available during a hold so it can receive lock while HIGH.
    // MQTT requests queue pulses; updateActuators starts them after mqttLoop returns.
    if (!timedActuatorBusy()) {
        connectWiFi();
        mqttLoop();
    }
    updateActuators();
#endif

#if ENABLE_NETWORK
    serviceMQTTActuatorEvents();
#endif
    // Reporting cadence is independent of acquisition/alert evaluation.
    uint32_t now = millis();
    if (uint32_t(now - lastSensorPublish) >= SENSOR_INTERVAL) {
        lastSensorPublish = now;
        reportSensorData();
    }

    updateActuators();
    delay(1); // Scheduler yield, not an actuator timing delay.
}
