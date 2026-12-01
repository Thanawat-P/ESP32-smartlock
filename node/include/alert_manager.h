#ifndef ALERT_MANAGER_H
#define ALERT_MANAGER_H

#include "config.h"
#include "sensor_data.h"

// Local detection interface; MQTT mapping is separate from detector algorithms.
enum class AlertType { Tamper, Acceleration, Rotation, Orientation, Temperature, Weight };
enum class TamperState { Normal, Active, Recovery };
struct MotionAlertSnapshot {
    MotionData reading{};
    uint32_t sampleTimestamp = 0, sequence = 0;
    bool baselineReady = false;
    float baselineX = 0, baselineY = 0, baselineZ = 0;
    float dynamicMagnitude = 0, gyroMagnitude = 0;
    float accelPeak = 0, gyroPeak = 0;
    float gravityX=0, gravityY=0, gravityZ=0, dynamicX=0, dynamicY=0, dynamicZ=0;
    bool accelerationReason = false, rotationReason = false;
    unsigned abnormalWindows = 0, coveredWindows = 0;
    uint32_t windowEnd = 0;
};
struct AlertEvent {
    AlertType type;
    bool active;
    float value;
    float threshold;
    uint32_t timestamp;
    bool hasMotion = false;
    MotionAlertSnapshot motion{};
};
using AlertEventSink = void (*)(const AlertEvent&);

inline const char* alertName(AlertType type) {
    switch (type) {
        case AlertType::Tamper: return "sustained_shake";
        case AlertType::Acceleration: return "acceleration_deviation";
        case AlertType::Rotation: return "rotation";
        case AlertType::Orientation: return "orientation_change";
        case AlertType::Temperature: return "high_temperature";
        case AlertType::Weight: return "weight_change";
    }
    return "unknown";
}
inline const char* alertUnit(AlertType type) {
    switch (type) {
        case AlertType::Tamper: return "abnormal_subwindows";
        case AlertType::Acceleration: return "m/s^2";
        case AlertType::Rotation: return "rad/s";
        case AlertType::Orientation: return "deg";
        case AlertType::Temperature: return "C";
        case AlertType::Weight: return "kg";
    }
    return "";
}

struct AlertLatch {
    bool active = false, confirming = false, clearing = false;
    uint32_t since = 0, clearSince = 0;
    void interrupt() { confirming = clearing = false; } // Invalid data never clears an alarm.
};

struct AlertManager {
    AlertEventSink sink = nullptr;
    AlertLatch acceleration, rotation, orientation, temperature, weight;
    bool baselineReady = false, baselineCollecting = false;
    uint32_t baselineSince = 0, baselineCount = 0;
    float anchorX = 0, anchorY = 0, anchorZ = 0;
    float sumX = 0, sumY = 0, sumZ = 0;
    float baselineX = 0, baselineY = 0, baselineZ = 0, baselineMagnitude = 0;
    float accelMagnitude = 0, gyroMagnitude = 0;
    bool weightArmed = false;
    float referenceWeight = 0;
    bool motionSeen = false, temperatureSeen = false, weightSeen = false;
    uint32_t motionSequence = 0, temperatureSequence = 0, weightSequence = 0;
    uint32_t lastMotion = 0, lastTemperature = 0, lastWeight = 0;
    bool motionContinuous = false, temperatureContinuous = false, weightContinuous = false;
    SensorReading<MotionData> eventMotion;
    struct Bucket { uint16_t valid = 0, abnormal = 0; bool accel = false, gyro = false; float accelPeak = 0, gyroPeak = 0; };
    Bucket buckets[SHAKE_SUBWINDOW_COUNT+1]{}; // Four complete bins plus current staging bin.
    unsigned bucketIndex = 0, abnormalWindows = 0, coveredWindows = 0;
    uint32_t bucketStart = 0, recoverySince = 0;
    bool windowStarted = false, gravityReady = false;
    float gravityX = 0, gravityY = 0, gravityZ = 0;
    float dynamicX = 0, dynamicY = 0, dynamicZ = 0, dynamicMagnitude = 0;
    bool accelerationReason = false, rotationReason = false;
    bool incidentAcceleration = false, incidentRotation = false;
    float incidentAccelPeak = 0, incidentGyroPeak = 0;
    TamperState tamperState = TamperState::Normal;

    void resetWindow() {
        for (auto& b : buckets) b = {};
        bucketIndex = abnormalWindows = coveredWindows = 0; windowStarted = false;
    }
    void motionGap() {
        resetWindow(); gravityReady = false;
        if (tamperState == TamperState::Recovery) tamperState = TamperState::Active;
    }
    void updateShake(const MotionData& m, uint32_t sampleTime, uint32_t dt, uint32_t now) {
        if (!gravityReady) {
            gravityX = baselineX; gravityY = baselineY; gravityZ = baselineZ;
            gravityReady = true;
        }
        const float alpha = expf(-float(dt)/GRAVITY_FILTER_TAU_MS);
        gravityX = alpha*gravityX + (1-alpha)*m.ax;
        gravityY = alpha*gravityY + (1-alpha)*m.ay;
        gravityZ = alpha*gravityZ + (1-alpha)*m.az;
        dynamicX = m.ax-gravityX; dynamicY = m.ay-gravityY; dynamicZ = m.az-gravityZ;
        dynamicMagnitude = vectorMagnitude(dynamicX,dynamicY,dynamicZ);
        accelerationReason = dynamicMagnitude > DYNAMIC_ACCEL_THRESHOLD;
        rotationReason = gyroMagnitude > GYRO_ALERT_THRESHOLD;
        if (!windowStarted) { bucketStart = sampleTime; windowStarted = true; }
        uint32_t steps = uint32_t(sampleTime-bucketStart)/SHAKE_SUBWINDOW_MS;
        if (steps >= SHAKE_SUBWINDOW_COUNT+1) { resetWindow(); bucketStart=sampleTime; windowStarted=true; }
        else for (uint32_t i=0;i<steps;++i) {
            bucketIndex=(bucketIndex+1)%(SHAKE_SUBWINDOW_COUNT+1);
            buckets[bucketIndex]={}; bucketStart+=SHAKE_SUBWINDOW_MS;
        }
        auto& b=buckets[bucketIndex];
        if (b.valid < UINT16_MAX) ++b.valid;
        if ((accelerationReason || rotationReason) && b.abnormal < UINT16_MAX) ++b.abnormal;
        b.accel |= accelerationReason; b.gyro |= rotationReason;
        b.accelPeak=fmaxf(b.accelPeak,dynamicMagnitude); b.gyroPeak=fmaxf(b.gyroPeak,gyroMagnitude);
        abnormalWindows=coveredWindows=0; bool covered=true;
        for (unsigned i=1;i<=SHAKE_SUBWINDOW_COUNT;++i) {
            const auto& entry=buckets[(bucketIndex+SHAKE_SUBWINDOW_COUNT+1-i)%(SHAKE_SUBWINDOW_COUNT+1)];
            covered &= entry.valid >= SHAKE_MIN_VALID_SAMPLES;
            if (entry.valid >= SHAKE_MIN_VALID_SAMPLES) ++coveredWindows;
            if (entry.abnormal >= SHAKE_MIN_ABNORMAL_SAMPLES) ++abnormalWindows;
        }
        if (tamperState == TamperState::Normal) {
            if (covered && abnormalWindows >= SHAKE_MIN_ABNORMAL_WINDOWS) {
                incidentAcceleration=incidentRotation=false;
                incidentAccelPeak=incidentGyroPeak=0;
                for (unsigned i=1;i<=SHAKE_SUBWINDOW_COUNT;++i) {
                    const auto& entry=buckets[(bucketIndex+SHAKE_SUBWINDOW_COUNT+1-i)%(SHAKE_SUBWINDOW_COUNT+1)];
                    incidentAcceleration |= entry.accel; incidentRotation |= entry.gyro;
                    incidentAccelPeak=fmaxf(incidentAccelPeak,entry.accelPeak);
                    incidentGyroPeak=fmaxf(incidentGyroPeak,entry.gyroPeak);
                }
                tamperState=TamperState::Active;
                emit(AlertType::Tamper,true,abnormalWindows,SHAKE_MIN_ABNORMAL_WINDOWS,now);
            }
        } else {
            bool quiet=dynamicMagnitude < SHAKE_RECOVERY_ACCEL && gyroMagnitude < SHAKE_RECOVERY_GYRO;
            if (!quiet) tamperState=TamperState::Active;
            else if (tamperState != TamperState::Recovery) {
                tamperState=TamperState::Recovery; recoverySince=sampleTime;
            } else if (uint32_t(sampleTime-recoverySince)>=SHAKE_RECOVERY_MS) {
                emit(AlertType::Tamper,false,abnormalWindows,SHAKE_MIN_ABNORMAL_WINDOWS,now);
                tamperState=TamperState::Normal; resetWindow();
                incidentAcceleration=incidentRotation=false;
            }
        }
        if (tamperState != TamperState::Normal) {
            incidentAcceleration |= accelerationReason; incidentRotation |= rotationReason;
        }
    }

    void emit(AlertType type, bool active, float value, float threshold, uint32_t now) {
        if (!sink) return;
        AlertEvent event{type, active, value, threshold, now};
        if (type == AlertType::Tamper || type == AlertType::Acceleration || type == AlertType::Rotation || type == AlertType::Orientation) {
            // Copy the evaluated sample, not a later reporting-time cache value.
            event.hasMotion = true;
            event.motion = {eventMotion.value, eventMotion.timestamp, eventMotion.sequence,
                            baselineReady, baselineX, baselineY, baselineZ};
            event.motion.dynamicMagnitude=dynamicMagnitude;
            event.motion.accelPeak=incidentAccelPeak; event.motion.gyroPeak=incidentGyroPeak;
            event.motion.gravityX=gravityX; event.motion.gravityY=gravityY; event.motion.gravityZ=gravityZ;
            event.motion.dynamicX=dynamicX; event.motion.dynamicY=dynamicY; event.motion.dynamicZ=dynamicZ;
            event.motion.gyroMagnitude=gyroMagnitude;
            event.motion.accelerationReason=incidentAcceleration;
            event.motion.rotationReason=incidentRotation;
            event.motion.abnormalWindows=abnormalWindows;
            event.motion.coveredWindows=coveredWindows;
            event.motion.windowEnd=bucketStart;
        }
        sink(event);
    }

    void evaluate(AlertType type, AlertLatch& latch, bool trigger, bool reset,
                  uint32_t confirmMs, uint32_t resetMs, float value,
                  float threshold, uint32_t now) {
        if (!latch.active) {
            latch.clearing = false;
            if (!trigger) { latch.confirming = false; return; }
            if (!latch.confirming) { latch.confirming = true; latch.since = now; }
            if (uint32_t(now - latch.since) >= confirmMs) {
                latch.active = true;
                latch.confirming = false;
                emit(type, true, value, threshold, now);
            }
        } else {
            if (!reset) { latch.clearing = false; return; }
            if (!latch.clearing) { latch.clearing = true; latch.clearSince = now; }
            if (uint32_t(now - latch.clearSince) >= resetMs) {
                latch.active = false;
                latch.clearing = false;
                emit(type, false, value, threshold, now);
            }
        }
    }

    void collectBaseline(const MotionData& m, uint32_t now) {
        if (gyroMagnitude > MOTION_STATIONARY_GYRO ||
            accelMagnitude < MOTION_BASELINE_MIN_MAGNITUDE ||
            accelMagnitude > MOTION_BASELINE_MAX_MAGNITUDE) {
            baselineCollecting = false;
            return;
        }
        if (!baselineCollecting) {
            baselineCollecting = true;
            baselineSince = now;
            baselineCount = 0;
            sumX = sumY = sumZ = 0;
            anchorX = m.ax; anchorY = m.ay; anchorZ = m.az;
        }
        // Anchor vector prevents quiet, gradual tilting from moving the baseline window.
        if (vectorMagnitude(m.ax-anchorX, m.ay-anchorY, m.az-anchorZ) > MOTION_BASELINE_TOLERANCE) {
            baselineCollecting = false;
            return;
        }
        sumX += m.ax; sumY += m.ay; sumZ += m.az; ++baselineCount;
        if (uint32_t(now - baselineSince) >= MOTION_BASELINE_MS &&
            baselineCount >= MOTION_BASELINE_MIN_SAMPLES) {
            baselineX = sumX / baselineCount;
            baselineY = sumY / baselineCount;
            baselineZ = sumZ / baselineCount;
            baselineMagnitude = vectorMagnitude(baselineX, baselineY, baselineZ);
            baselineReady = true; // Frozen until explicit initialization/reboot, never auto-adapted.
            baselineCollecting = false;
        }
    }

    void disarmWeightMonitoring() { weightArmed = weightContinuous = false; weight = {}; }
    bool armWeightMonitoring(const SensorReading<float>& reference, uint32_t now) {
        if (!ENABLE_WEIGHT_ALERTS || !readingFresh(reference, now, WEIGHT_MAX_AGE_MS) ||
            !validWeight(reference.value)) return false;
        referenceWeight = reference.value;
        weightArmed = true;
        weight = {};
        weightSeen = false;
        weightContinuous = false;
        return true;
    }

    void update(const SensorSnapshot& data, uint32_t now, bool authorizedAccess = false,
                const SensorReading<float>* fastWeight = nullptr) {
        if (authorizedAccess) disarmWeightMonitoring(); // Unlock never automatically rearms.
        const auto& mr = data.motion;
        if (!readingFresh(mr, now, MOTION_MAX_AGE_MS) || !validMotion(mr.value)) {
            acceleration.interrupt(); rotation.interrupt(); orientation.interrupt();
            baselineCollecting = false; motionContinuous = false; motionGap();
        } else if (!motionSeen || mr.sequence != motionSequence) {
            if (!motionContinuous || uint32_t(mr.timestamp-lastMotion) > MOTION_MAX_AGE_MS) {
                acceleration.interrupt(); rotation.interrupt(); orientation.interrupt();
                baselineCollecting = false; motionGap();
            }
            const uint32_t dt = motionContinuous ? uint32_t(mr.timestamp-lastMotion) : MOTION_SAMPLE_MS;
            motionSeen = motionContinuous = true;
            motionSequence = mr.sequence; lastMotion = mr.timestamp;
            eventMotion = mr;
            const auto& m = mr.value;
            accelMagnitude = vectorMagnitude(m.ax, m.ay, m.az);
            gyroMagnitude = vectorMagnitude(m.gx, m.gy, m.gz);
            if (!baselineReady) {
                collectBaseline(m, mr.timestamp);
            } else {
                updateShake(m, mr.timestamp, dt, now);
#if ENABLE_ORIENTATION_ALERTS
                float deviation = fabsf(accelMagnitude-baselineMagnitude);
                if (accelMagnitude > 0.001f) {
                    float cosine = (m.ax*baselineX + m.ay*baselineY + m.az*baselineZ) /
                                   (accelMagnitude*baselineMagnitude);
                    cosine = fmaxf(-1.0f, fminf(1.0f, cosine));
                    float angle = acosf(cosine) * 57.29577951308232f;
                    bool stable = gyroMagnitude <= MOTION_STATIONARY_GYRO &&
                                  deviation <= ACCEL_DEVIATION_RESET;
                    evaluate(AlertType::Orientation, orientation,
                             stable && angle >= ORIENTATION_THRESHOLD_DEG,
                             stable && angle <= ORIENTATION_RESET_DEG,
                             ORIENTATION_CONFIRM_MS, MOTION_ALERT_RESET_MS,
                             angle, ORIENTATION_THRESHOLD_DEG, now);
                } else orientation.interrupt();
#endif
            }
        }

        const auto& tr = data.temperature;
        if (!readingFresh(tr, now, TEMPERATURE_MAX_AGE_MS) || !validTemperature(tr.value)) {
            temperature.interrupt(); temperatureContinuous = false;
        } else if (!temperatureSeen || tr.sequence != temperatureSequence) {
            if (!temperatureContinuous || uint32_t(tr.timestamp-lastTemperature) > TEMPERATURE_MAX_AGE_MS)
                temperature.interrupt();
            temperatureSeen = temperatureContinuous = true;
            temperatureSequence = tr.sequence; lastTemperature = tr.timestamp;
            evaluate(AlertType::Temperature, temperature, tr.value >= TEMPERATURE_ALERT_C,
                     tr.value <= TEMPERATURE_ALERT_C-TEMPERATURE_HYSTERESIS_C,
                     TEMPERATURE_CONFIRM_MS, 0, tr.value, TEMPERATURE_ALERT_C, now);
        }

        const auto& wr = fastWeight ? *fastWeight : data.weight;
        if (!ENABLE_WEIGHT_ALERTS || !weightArmed || authorizedAccess) return;
        if (!readingUsable(wr, now, WEIGHT_MAX_AGE_MS, validWeight)) {
            weight.interrupt(); weightContinuous = false;
        }
        else if (!weightSeen || wr.sequence != weightSequence) {
            if (!weightContinuous || uint32_t(wr.timestamp-lastWeight) > WEIGHT_MAX_AGE_MS)
                weight.interrupt();
            weightContinuous = true; lastWeight = wr.timestamp;
            weightSeen = true; weightSequence = wr.sequence;
            float change = fabsf(wr.value-referenceWeight);
            if (!isfinite(change)) { weight.interrupt(); return; }
            evaluate(AlertType::Weight, weight, change >= WEIGHT_CHANGE_THRESHOLD_KG,
                     change <= WEIGHT_CHANGE_RESET_KG, 0, MOTION_ALERT_RESET_MS,
                     change, WEIGHT_CHANGE_THRESHOLD_KG, now);
        }
    }
};

static_assert(SHAKE_SUBWINDOW_MS > 0 && SHAKE_RECOVERY_MS > 0, "Invalid duration");
static_assert(SHAKE_MIN_ABNORMAL_SAMPLES > 0 && SHAKE_MIN_VALID_SAMPLES <= UINT16_MAX && SHAKE_MIN_ABNORMAL_WINDOWS > 0, "Invalid sample coverage");
static_assert(SHAKE_SUBWINDOW_COUNT*SHAKE_SUBWINDOW_MS == SHAKE_WINDOW_MS, "Window dimensions must agree");
static_assert(SHAKE_SUBWINDOW_COUNT > 0 && SHAKE_MIN_ABNORMAL_WINDOWS <= SHAKE_SUBWINDOW_COUNT, "Invalid window count");
static_assert(SHAKE_MIN_VALID_SAMPLES >= SHAKE_MIN_ABNORMAL_SAMPLES && GRAVITY_FILTER_TAU_MS > 0, "Invalid coverage/filter settings");
inline AlertManager alertManager;
inline void initAlertManager(AlertEventSink sink = nullptr) {
    alertManager = {};
    alertManager.sink = sink;
}

#endif
