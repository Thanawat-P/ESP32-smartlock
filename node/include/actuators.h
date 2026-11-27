#ifndef ACTUATORS_H
#define ACTUATORS_H

#include <Arduino.h>
#include "config.h"

inline void initActuators() {
#if ENABLE_ACTUATORS

    // Preload idle level before enabling output to avoid a startup pulse.
    digitalWrite(SOLENOID_PIN, SOLENOID_INACTIVE_LEVEL);
    pinMode(SOLENOID_PIN, OUTPUT);

    Serial.println("Solenoid enabled (manual/MQTT commands only)");
#else
    // Do not drive an unvalidated relay. Its input needs an external idle bias.
    pinMode(SOLENOID_PIN, INPUT);
    Serial.println("Solenoid disabled: hardware/polarity validation required");
#endif

#if ENABLE_BUZZER
    // Arduino Core 2.x LEDC API; initialize silently.
    digitalWrite(BUZZER_PIN, LOW);
    ledcSetup(BUZZER_PWM_CHANNEL, BUZZER_FREQUENCY_HZ, 8);
    ledcAttachPin(BUZZER_PIN, BUZZER_PWM_CHANNEL);
    ledcWriteTone(BUZZER_PWM_CHANNEL, 0);
    Serial.println("Passive buzzer ready (silent until commanded)");
#else
    pinMode(BUZZER_PIN, INPUT);
    Serial.println("Buzzer disabled");
#endif
}

// =====================================
// SOLENOID
// =====================================

inline void unlockLocker() {
#if ENABLE_ACTUATORS

    digitalWrite(SOLENOID_PIN, SOLENOID_ACTIVE_LEVEL);
    // Finish the pulse here: blocking Wi-Fi/MQTT reconnects must not extend it.
    delay(SOLENOID_PULSE_MS);
    digitalWrite(SOLENOID_PIN, SOLENOID_INACTIVE_LEVEL);

    Serial.println("Locker unlock pulse complete (physical state unverified)");
#else
    Serial.println("Solenoid disabled: confirm hardware/polarity before enabling ENABLE_ACTUATORS");
#endif
}

inline void lockLocker() {
#if ENABLE_ACTUATORS

    digitalWrite(SOLENOID_PIN, SOLENOID_INACTIVE_LEVEL);

    Serial.println("Relay set inactive (physical lock state unverified)");
#else
    Serial.println("Solenoid disabled: lockLocker");
#endif
}

// =====================================
// BUZZER
// =====================================

inline void buzzerOn() {
#if ENABLE_BUZZER

    ledcWriteTone(BUZZER_PWM_CHANNEL, BUZZER_FREQUENCY_HZ);

    Serial.println("Buzzer ON");
#else
    Serial.println("Buzzer disabled: buzzerOn");
#endif
}

inline void buzzerOff() {
#if ENABLE_BUZZER

    ledcWriteTone(BUZZER_PWM_CHANNEL, 0);

    Serial.println("Buzzer OFF");
#else
    Serial.println("Buzzer disabled: buzzerOff");
#endif
}

inline void testBuzzer() {
#if ENABLE_BUZZER
    buzzerOn();
    delay(BUZZER_TEST_MS);
    buzzerOff();
#else
    Serial.println("Buzzer test ignored: ENABLE_BUZZER is 0");
#endif
}

#endif
