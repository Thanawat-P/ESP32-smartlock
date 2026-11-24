#include <Arduino.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include "config.h"

OneWire oneWire(TEMP_PIN);
DallasTemperature sensors(&oneWire);

void setup() {
    Serial.begin(115200);
    delay(1000);

    sensors.begin();

    Serial.println("KY-001 Temperature Test");
    Serial.printf("GPIO: %d\n", TEMP_PIN);
    Serial.printf("Sensors found: %d\n",
                  sensors.getDeviceCount());
}

void loop() {
    sensors.requestTemperatures();

    float tempC = sensors.getTempCByIndex(0);

    if (tempC == DEVICE_DISCONNECTED_C) {
        Serial.println("Temperature sensor disconnected!");
    } else {
        Serial.printf("Temperature: %.2f C\n", tempC);
    }

    delay(2000);
}