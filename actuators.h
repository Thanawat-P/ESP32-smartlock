
#ifndef ACTUATORS_H
#define ACTUATORS_H

#include <Arduino.h>
#include "config.h"

inline void initActuators() {

    pinMode(SOLENOID_PIN, OUTPUT);
    pinMode(BUZZER_PIN, OUTPUT);

    digitalWrite(SOLENOID_PIN, LOW);
    digitalWrite(BUZZER_PIN, LOW);

    Serial.println("Actuators initialized");
}

// =====================================
// SOLENOID
// =====================================

inline void unlockLocker() {

    digitalWrite(SOLENOID_PIN, HIGH);

    Serial.println("Locker UNLOCKED");
}

inline void lockLocker() {

    digitalWrite(SOLENOID_PIN, LOW);

    Serial.println("Locker LOCKED");
}

// =====================================
// BUZZER
// =====================================

inline void buzzerOn() {

    digitalWrite(BUZZER_PIN, HIGH);

    Serial.println("Buzzer ON");
}

inline void buzzerOff() {

    digitalWrite(BUZZER_PIN, LOW);

    Serial.println("Buzzer OFF");
}

#endif
