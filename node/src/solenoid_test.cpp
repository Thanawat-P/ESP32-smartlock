#include <Arduino.h>
#include "config.h"

void setup() {
    Serial.begin(115200);

    digitalWrite(SOLENOID_PIN, SOLENOID_INACTIVE_LEVEL);
    pinMode(SOLENOID_PIN, OUTPUT);

    Serial.println("Relay Test");
    Serial.printf("Configured relay levels: active=%d, idle=%d\n",
                  SOLENOID_ACTIVE_LEVEL, SOLENOID_INACTIVE_LEVEL);
#if !SOLENOID_POLARITY_VERIFIED
    Serial.println("Unverified polarity: test with solenoid/load disconnected first.");
#endif
}

void loop() {
    Serial.println("Relay ON");
    digitalWrite(SOLENOID_PIN, SOLENOID_ACTIVE_LEVEL);
    delay(SOLENOID_PULSE_MS);

    Serial.println("Relay OFF");
    digitalWrite(SOLENOID_PIN, SOLENOID_INACTIVE_LEVEL);
    delay(5000);
}
