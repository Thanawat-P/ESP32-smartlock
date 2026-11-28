#ifndef ACTUATORS_H
#define ACTUATORS_H

#include <Arduino.h>
#include "config.h"

inline bool solenoidPending = false;
inline bool solenoidActive = false;
inline bool solenoidRemoteHold = false;
inline bool solenoidHasStopped = false;
inline uint32_t solenoidStartedAt = 0;
inline uint32_t solenoidStoppedAt = 0;
inline uint32_t unlockRequestSequence = 0; // Intent observer; not physical lock feedback.
inline bool buzzerPending = false;
inline bool buzzerTimed = false;
inline uint32_t buzzerStartedAt = 0;
enum class BuzzerOwner { None, ManualPulse, ManualContinuous, RemotePulse, Alert, TamperContinuous };
struct RemoteBeepState {
    bool started = false, finished = false, completed = false;
    uint32_t startedAt = 0, stoppedAt = 0;
};
inline RemoteBeepState remoteBeep;
inline bool tamperSoundIncident = false;
inline BuzzerOwner buzzerOwner = BuzzerOwner::None;
inline uint32_t buzzerDurationMs = BUZZER_TEST_MS;
inline bool buzzerToneOn = false;
inline bool alertSoundRequested = false;
inline uint32_t lastAlertSoundAt = 0;

inline void actuatorDiagnostic(const char* event) {
#if ACTUATOR_DIAGNOSTICS
    Serial.printf("[actuator %lu ms] %s\n", millis(), event);
#endif
}

inline bool timedActuatorBusy() {
    return solenoidPending || (!SOLENOID_HOLD_MODE && solenoidActive) || buzzerPending || buzzerTimed;
}

inline void initActuators() {
    solenoidPending = solenoidActive = solenoidHasStopped = false;
    solenoidRemoteHold = false;
    unlockRequestSequence = 0;
    buzzerPending = buzzerTimed = false;
    buzzerOwner = BuzzerOwner::None;
    tamperSoundIncident = false;
    buzzerToneOn = alertSoundRequested = false;
    remoteBeep = {};
#if ENABLE_ACTUATORS
    digitalWrite(SOLENOID_PIN, SOLENOID_INACTIVE_LEVEL);
    pinMode(SOLENOID_PIN, OUTPUT);
#else
    pinMode(SOLENOID_PIN, INPUT); // External idle bias required.
#endif
#if ENABLE_BUZZER
    digitalWrite(BUZZER_PIN, LOW);
    ledcSetup(BUZZER_PWM_CHANNEL, BUZZER_FREQUENCY_HZ, 8);
    ledcAttachPin(BUZZER_PIN, BUZZER_PWM_CHANNEL);
    ledcWriteTone(BUZZER_PWM_CHANNEL, 0);
#else
    pinMode(BUZZER_PIN, INPUT);
#endif
}

// Queue only: MQTT callbacks must return before GPIO activation.
inline bool requestSolenoidOn(bool remote = false) {
#if ENABLE_ACTUATORS
    if (solenoidPending || solenoidActive ||
        (solenoidHasStopped && uint32_t(millis() - solenoidStoppedAt) < SOLENOID_REST_MS)) {
        return false; // Never renew an active deadline or queue a second pulse.
    }
    solenoidPending = true;
    solenoidRemoteHold = SOLENOID_HOLD_MODE && remote;
    actuatorDiagnostic("solenoid queued");
    return true;
#else
    Serial.println("Solenoid disabled");
    return false;
#endif
}

inline void stopSolenoid() {
    solenoidPending = false;
    solenoidRemoteHold = false;
#if ENABLE_ACTUATORS
    digitalWrite(SOLENOID_PIN, SOLENOID_INACTIVE_LEVEL);
#endif
    if (solenoidActive) {
        solenoidHasStopped = true;
        solenoidStoppedAt = millis();
    }
    solenoidActive = false;
}

// Verified hold installation: HIGH extends the bolt (lock), LOW retracts it.
// Preserve the previous pulse command mapping in environments without hold mode.
inline bool unlockLocker(bool remote = false) {
#if SOLENOID_HOLD_MODE
    stopSolenoid();
    if (!ENABLE_ACTUATORS) return false;
#else
    if (!requestSolenoidOn(remote)) return false;
#endif
    ++unlockRequestSequence;
    return true;
}

inline bool lockLocker(bool remote = false) {
#if SOLENOID_HOLD_MODE
    return requestSolenoidOn(remote);
#else
    stopSolenoid();
    return ENABLE_ACTUATORS;
#endif
}

inline void finishRemoteBeep(bool completed) {
    if (buzzerOwner != BuzzerOwner::RemotePulse || remoteBeep.finished) return;
    remoteBeep.finished = true;
    remoteBeep.completed = completed;
    remoteBeep.stoppedAt = millis();
}

inline bool requestRemoteBeep(uint32_t duration) {
#if ENABLE_BUZZER
    if (duration < BUZZER_REMOTE_MIN_MS || duration > BUZZER_REMOTE_MAX_MS ||
        tamperSoundIncident || buzzerOwner != BuzzerOwner::None || buzzerPending || buzzerTimed) return false;
    remoteBeep = {};
    buzzerOwner = BuzzerOwner::RemotePulse;
    buzzerDurationMs = duration;
    buzzerPending = true; // GPIO starts only after the network callback returns.
    return true;
#else
    return false;
#endif
}

inline void buzzerOn() {
    finishRemoteBeep(false);
    buzzerPending = buzzerTimed = false; // MQTT on remains continuous until off.
    buzzerOwner = BuzzerOwner::ManualContinuous;
    buzzerToneOn = true;
#if ENABLE_BUZZER
    ledcWriteTone(BUZZER_PWM_CHANNEL, BUZZER_FREQUENCY_HZ);
#endif
}

inline void buzzerOff() {
    finishRemoteBeep(false);
    buzzerPending = buzzerTimed = false;
    buzzerOwner = BuzzerOwner::None;
    buzzerToneOn = false;
#if ENABLE_BUZZER
    ledcWriteTone(BUZZER_PWM_CHANNEL, 0);
#endif
}

inline void testBuzzer() {
#if ENABLE_BUZZER
    // Explicit manual commands preempt alert sound; auto alerts never preempt manual.
    if (buzzerOwner == BuzzerOwner::ManualPulse && (buzzerPending || buzzerTimed)) return;
    if (buzzerOwner == BuzzerOwner::Alert || buzzerOwner == BuzzerOwner::TamperContinuous ||
        buzzerOwner == BuzzerOwner::RemotePulse) buzzerOff();
    buzzerOwner = BuzzerOwner::ManualPulse;
    buzzerDurationMs = BUZZER_TEST_MS;
    buzzerPending = true;
#endif
}

inline bool requestAlertBeep() {
#if ENABLE_BUZZER
    if (buzzerOwner != BuzzerOwner::None || buzzerPending || buzzerTimed ||
        (alertSoundRequested && uint32_t(millis()-lastAlertSoundAt) < ALERT_BEEP_COOLDOWN_MS)) return false;
    alertSoundRequested = true;
    lastAlertSoundAt = millis();
    buzzerOwner = BuzzerOwner::Alert;
    buzzerDurationMs = ALERT_BEEP_DURATION_MS;
    buzzerPending = true;
    return true;
#else
    return false;
#endif
}

// Edge-triggered incident sound: no timed envelope/cooldown for tamper.
// Manual off/x leaves the incident latch set, so the same incident cannot resume.
inline void beginTamperSound() {
    if (tamperSoundIncident) return;
    tamperSoundIncident = true;
#if ENABLE_BUZZER
    if (buzzerOwner == BuzzerOwner::ManualPulse || buzzerOwner == BuzzerOwner::ManualContinuous) return;
    buzzerOff();
    buzzerOwner = BuzzerOwner::TamperContinuous;
    buzzerToneOn = true;
    ledcWriteTone(BUZZER_PWM_CHANNEL, BUZZER_FREQUENCY_HZ);
#endif
}

inline void endTamperSound() {
    tamperSoundIncident = false;
    if (buzzerOwner == BuzzerOwner::TamperContinuous) buzzerOff();
}

inline void stopActuators() {
    // Clear both outputs before any diagnostics or further processing.
    if (SOLENOID_HOLD_MODE) unlockLocker();
    else stopSolenoid();
    buzzerOff();
    actuatorDiagnostic("all stopped");
}

inline void updateActuators() {
    const uint32_t now = millis();
    const bool solenoidExpired = !SOLENOID_HOLD_MODE && solenoidActive && uint32_t(now - solenoidStartedAt) >= SOLENOID_PULSE_MS;
    const bool buzzerExpired = buzzerTimed && uint32_t(now - buzzerStartedAt) >= buzzerDurationMs;
    if (solenoidExpired) stopSolenoid();
    if (buzzerExpired) { finishRemoteBeep(true); buzzerOff(); }
#if ENABLE_ACTUATORS
    if (solenoidPending) {
        solenoidPending = false;
        solenoidStartedAt = millis();
        solenoidActive = true;
        digitalWrite(SOLENOID_PIN, SOLENOID_ACTIVE_LEVEL);
        actuatorDiagnostic("solenoid on");
    }
#endif
#if ENABLE_BUZZER
    if (buzzerPending) {
        buzzerPending = false;
        buzzerStartedAt = millis();
        buzzerTimed = true;
        buzzerToneOn = true;
        if (buzzerOwner == BuzzerOwner::RemotePulse) {
            remoteBeep.started = true;
            remoteBeep.startedAt = buzzerStartedAt;
        }
        ledcWriteTone(BUZZER_PWM_CHANNEL, BUZZER_FREQUENCY_HZ);
        actuatorDiagnostic("buzzer pulse on");
    }
    if (buzzerTimed && buzzerOwner == BuzzerOwner::Alert) {
        bool on = uint32_t(millis()-buzzerStartedAt) % (ALERT_BEEP_ON_MS+ALERT_BEEP_OFF_MS) < ALERT_BEEP_ON_MS;
        if (on != buzzerToneOn) {
            buzzerToneOn = on;
            ledcWriteTone(BUZZER_PWM_CHANNEL, on ? BUZZER_FREQUENCY_HZ : 0);
        }
    }
#endif
    if (solenoidExpired) actuatorDiagnostic("solenoid off (deadline)");
    if (buzzerExpired) actuatorDiagnostic("buzzer off (deadline)");
}

#endif
