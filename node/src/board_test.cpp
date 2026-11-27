#include <Arduino.h>

void setup() {
    Serial.begin(115200);
    delay(1000);

    Serial.println("Board ready: DOIT ESP32 DevKit V1 smoke test");
    Serial.printf("Chip model: %s\n", ESP.getChipModel());
    Serial.printf("CPU frequency: %u MHz\n", ESP.getCpuFreqMHz());
    Serial.printf("Flash size: %u bytes\n", ESP.getFlashChipSize());
    Serial.printf("PSRAM size: %u bytes\n", ESP.getPsramSize());
}

void loop() {
    delay(2000);
    Serial.printf("Heartbeat: %lu ms\n", millis());
}
