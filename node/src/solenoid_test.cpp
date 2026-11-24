#include <Arduino.h>
#include "config.h"

void setup() {
    Serial.begin(115200);

    digitalWrite(SOLENOID_PIN, LOW);
    pinMode(SOLENOID_PIN, OUTPUT);

    Serial.println("Relay Test");
}

void loop() {
    Serial.println("Relay ON");
    digitalWrite(SOLENOID_PIN, HIGH);
    delay(500);

    Serial.println("Relay OFF");
    digitalWrite(SOLENOID_PIN, LOW);
    delay(5000);
}