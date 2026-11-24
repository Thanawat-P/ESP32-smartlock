# Smart Locker ESP32 Node — PlatformIO

Adapted from the six original Arduino files for YD-ESP32-23 ESP32-S3 (16 MB quad flash, 8 MB octal PSRAM), using the working COM/UART configuration and Espressif32 platform 6.12.0. Source review only; not compiled or tested on hardware in this environment.

## Phase 1 — HX711 only (default)
1. Copy the contents of this node/ into smart-locker/node/. Back up existing platformio.ini and src/main.cpp first. Do not create node/node/.
2. Open smart-locker/node/ in VS Code with PlatformIO. Use the COM port and one USB power source. Close the Serial Monitor before uploading. Other sensors/actuators should remain disconnected.
3. Wiring for a compatible 3.3 V HX711 module: VCC -> 3V3, GND -> GND, DOUT -> GPIO4, SCK -> GPIO5. Confirm labels and load cell wire functions with the actual hardware.
4. Build and upload the default hx711_test environment, then open Serial Monitor at 115200. Optional PlatformIO terminal commands: `pio run -e hx711_test`, `pio run -e hx711_test -t upload`, `pio device monitor -b 115200`.
5. Record unloaded raw readings, then readings with a known weight. The raw count should change and return close to baseline when removed. No kilograms yet.

## Full node (later, not ready for deployment)
Select locker_full explicitly only after all hardware is tested. Copy include/secrets.example.h to include/secrets.h and set Wi-Fi and broker address; the latter file is ignored by Git. Default node ID and MQTT topic names from the original config are kept. Corrected inconsistent topic macro names in mqtt_handler.h and ArduinoJson 7 dependency. C++17 is enabled for inline variables.

Provisional GPIO assignments: HX711 4/5 (current wiring); MPU6050 SDA17/SCL18 (previous lab); DS18B20 6; buzzer 7; solenoid driver 8. Confirm remaining pins and electrical interfaces before wiring. ENABLE_ACTUATORS is 0 by default; MQTT commands are ignored until intentionally enabled. A suitable external solenoid driver, flyback protection, power supply, active polarity and safe default behavior must be verified first. No physical lock-state feedback; statuses report commands only.

Weight is not published until HX711_CALIBRATED is set to 1 with measured HX711_ZERO_OFFSET and signed HX711_CALIBRATION_FACTOR (counts/kg). Auto-tare on boot was removed to avoid zeroing a deposited item. Original MQTT timestamp field is uptime in milliseconds (millis), not wall time. Original Wi-Fi/MQTT reconnect loops are blocking; local alarm logic, acknowledgements, LWT, authentication and robust failure handling are not implemented. Full node is a starting point for Phase 2, not validated production firmware.

## Source mapping
- smart_locker_esp32.ino -> src/locker_main.cpp
- Original five headers -> include/ (adapted as described)
- src/main.cpp -> new isolated raw HX711 test
