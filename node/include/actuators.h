#ifndef ACTUATORS_H
#define ACTUATORS_H

#include <Arduino.h>
#include "config.h"

inline void initActuators() {
#if ENABLE_ACTUATORS

    pinMode(SOLENOID_PIN, OUTPUT);
    pinMode(BUZZER_PIN, OUTPUT);

    digitalWrite(SOLENOID_PIN, LOW);
    digitalWrite(BUZZER_PIN, LOW);

    Serial.println("Actuators initialized");
#else
    Serial.println("Actuators disabled: initActuators");
#endif
}

// =====================================
// SOLENOID
// =====================================

inline void unlockLocker() {
#if ENABLE_ACTUATORS

    digitalWrite(SOLENOID_PIN, HIGH);

    Serial.println("Locker UNLOCKED");
#else
    Serial.println("Actuators disabled: unlockLocker");
#endif
}

inline void lockLocker() {
#if ENABLE_ACTUATORS

    digitalWrite(SOLENOID_PIN, LOW);

    Serial.println("Locker LOCKED");
#else
    Serial.println("Actuators disabled: lockLocker");
#endif
}

// =====================================
// BUZZER
// =====================================

inline void buzzerOn() {
#if ENABLE_ACTUATORS

    digitalWrite(BUZZER_PIN, HIGH);

    Serial.println("Buzzer ON");
#else
    Serial.println("Actuators disabled: buzzerOn");
#endif
}

inline void buzzerOff() {
#if ENABLE_ACTUATORS

    digitalWrite(BUZZER_PIN, LOW);

    Serial.println("Buzzer OFF");
#else
    Serial.println("Actuators disabled: buzzerOff");
#endif
}

#endif
