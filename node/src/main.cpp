#include <Arduino.h>
#include <HX711.h>
#include "config.h"

HX711 scale;

void setup() {
    Serial.begin(115200);
    delay(1500);
    Serial.println("HX711 raw test - Smart Locker");
    Serial.printf("DOUT: GPIO%d, SCK: GPIO%d\n", HX711_DOUT, HX711_SCK);
    scale.begin(HX711_DOUT, HX711_SCK);
}

void loop() {
    if (scale.wait_ready_timeout(1000)) {
        long raw = scale.read();
        Serial.printf("Raw: %ld\n", raw);
    } else {
        Serial.println("HX711 not ready - check VCC, GND, DOUT and SCK");
    }
    delay(500);
}
