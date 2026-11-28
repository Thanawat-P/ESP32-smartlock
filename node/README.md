# Smart Locker — ESP32 Node

Firmware สำหรับ **DOIT ESP32 DevKit V1 (ESP-WROOM-32)** ใช้ PlatformIO `espressif32@6.12.0`, Arduino Core 2.0.17, C++17 และ flash/partition เริ่มต้นของบอร์ด

| ต้องการ | อ่านที่ |
| --- | --- |
| เริ่มใช้ ต่อสาย เลือกโปรแกรม และเข้าใจ alert | README นี้ |
| เชื่อม gateway/backend: topics, JSON, command, ACK | [MQTT contract](docs/MQTT_CONTRACT.md) |
| รัน tests ตั้ง broker ตรวจฮาร์ดแวร์ และย้ายไป Pi | [คู่มือทดสอบ](docs/TESTING.md) |

## เริ่มใช้งาน

รันจาก `smart-locker/node/` ปิด Serial Monitor ก่อน upload:

```sh
pio run -e offline_locker_full
pio run -e offline_locker_full -t upload
pio device monitor -e offline_locker_full -b 115200
```

หากหา `pio` ไม่เจอ ใช้ PlatformIO terminal หรือ `~/.platformio/penv/bin/pio` หากมีหลายบอร์ดใช้ `pio device list` แล้วระบุ `--upload-port PORT` / monitor `--port PORT`

## เลือกโปรแกรม

เปลี่ยนชื่อหลัง `-e` แล้ว upload ใหม่ ไม่ต้องแก้ `ENABLE_NETWORK` ค่า default ปัจจุบันคือ `locker_full`; ใน `platformio.ini` ให้มี `default_envs` ที่ไม่ใช่ comment เพียงบรรทัดเดียว

| Environment | การทำงาน |
| --- | --- |
| `board_test` | Chip/CPU/flash/PSRAM และ heartbeat ทุก 2 s; ไม่ใช้ sensor/network |
| `hx711_test` | HX711 raw counts สำหรับคาลิเบรต |
| `mpu6050_test` | Accel (m/s²), gyro (rad/s) |
| `ky001_test` | DS18B20 (°C) |
| `buzzer_test` | ทำนอง passive buzzer |
| `solenoid_test` | Relay pulse 500 ms แล้วพัก 5 s วนซ้ำ |
| `offline_locker_full` | Sensor + local alerts + Serial commands; ไม่มี Wi-Fi/MQTT |
| `locker_full` | Firmware รวมพร้อม Wi-Fi/MQTT |

บอร์ดที่ยังไม่เคยตรวจให้เริ่ม `board_test` โดยถอดอุปกรณ์ภายนอก ส่วน online ให้ตั้ง local credentials และ broker ตาม [คู่มือทดสอบ](docs/TESTING.md#3-manual-lan-deployment)

## การต่อสายและ actuator

ใช้หมายเลข **GPIO** ตาม [config.h](include/config.h) ไม่ใช่ลำดับขาบน header

| อุปกรณ์ | สัญญาณ → GPIO |
| --- | --- |
| HX711 | DOUT → 32, SCK → 33 |
| MPU6050 | SDA → 21, SCL → 22; address `0x68` |
| KY-001 / DS18B20 | DATA → 25 |
| Passive buzzer / driver | Control → 26 |
| Relay / solenoid driver | IN → 27 |

ปิดไฟก่อนแก้สาย ใช้ logic 3.3V และ GND ร่วม ห้ามป้อน 5V เข้า GPIO DS18B20 ใช้ไฟสามสาย พร้อม pull-up DATA ไป 3V3 ประมาณ 4.7 kΩ หากโมดูลไม่มีให้ Relay/driver ต้องรับสัญญาณ 3.3V ได้; solenoid ใช้ไฟภายนอกตามสเปกพร้อมวงจรป้องกันแรงดันย้อน ห้ามจ่ายจาก GPIO/3V3

Relay ใช้ **HIGH = active, LOW = idle** ตาม test เดิมที่ผู้ใช้รายงานว่าทำงานได้ ควรมี external pull-down ให้ idle ระหว่าง reset; ตรวจ polarity ใหม่เมื่อเปลี่ยนโมดูล ค่า `ENABLE_BUZZER`, `ENABLE_ACTUATORS`, `SOLENOID_POLARITY_VERIFIED` ปัจจุบันเป็น `1` ถ้าปิด gate ขาจะเป็น INPUT และต้องมี idle bias ภายนอก

ทั้งสองโหมดรวมรับหนึ่งตัวอักษรแล้วกด Enter หลัง `System Ready!`:

| Serial | การทำงาน |
| --- | --- |
| `b` | Buzzer 2 kHz นาน 250 ms |
| `s` | Solenoid pulse 500 ms แล้วหยุดเอง |
| `x` | ยกเลิก pending/active actuator เมื่อประมวลผล |
| `h` | แสดงคำสั่ง |

Serial `s` และ MQTT `unlock` ใช้ pulse 500 ms แล้วพัก 5 s คำสั่งซ้ำไม่ต่อเวลา/เข้าคิวเพิ่ม; `x` หยุดเมื่อประมวลผล ระหว่าง timed output จะพัก MQTT จึงไม่ใช่ remote emergency stop ไม่มีการ unlock อัตโนมัติจาก alert/startup/reconnect และไม่มี sensor ยืนยันตำแหน่งกลอน

## Sensor และ local alerts

Sampling แยกจาก reporting: MPU 20 ms, HX711 100 ms เมื่อ ready, DS18B20 1000 ms แบบ async; Serial/MQTT sensor report ทุก 1000 ms ทุก interval เป็น best-effort ตั้งค่าใน `config.h`; acquisition อยู่ [sensors.h](include/sensors.h), detection อยู่ [alert_manager.h](include/alert_manager.h)

HX711 ใช้ `(raw - 8823) / 5762.6623` counts/kg ผ่าน library เพียงครั้งเดียว ไม่มี auto-tare; ค่านอกช่วง 0–10 kg รวมค่าติดลบเป็น invalid และงดส่ง ไม่แทนด้วยศูนย์หรือ clamp Calibration ยังเป็น **เบื้องต้น**: empty 16 samples เฉลี่ย 8823.0625, loaded 14 samples เฉลี่ย 11358.5714 อ้างอิงขวดเต็ม 420 ml ที่ประมาณ 0.440 kg ไม่ใช่มวลชั่งยืนยัน ใช้หนึ่ง sample ต่อรอบ; ตรวจซ้ำด้วยมวลที่รู้จริงหลายจุดก่อนอ้างความแม่นยำ

Tamper ใช้ `dynamic = accel - gravity` โดย gravity low-pass `alpha = exp(-dt/250 ms)`; วางนิ่งอย่างน้อย 2 s / 50 samples เพื่อเก็บ baseline ไม่สมมติว่าค่าแรงโน้มถ่วงต้องเป็น 9.81

| เงื่อนไขทดลอง | ค่าเริ่มต้น |
| --- | --- |
| Abnormal sample | Dynamic magnitude >2.0 m/s² **OR** gyro magnitude >1.5 rad/s |
| Motion window | 4 ช่วงที่จบแล้ว ×500 ms; อีกหนึ่งช่องเก็บช่วงปัจจุบัน |
| Coverage / abnormal | ทุกช่วง ≥15 valid samples; ช่วง abnormal ต้องมี ≥5 abnormal samples |
| เริ่ม incident | ≥3/4 ช่วง abnormal พร้อม coverage ครบ 4/4 |
| Recovery | Dynamic <1.0 และ gyro <0.75 ต่อเนื่อง 2 s |
| Temperature | ≥45°C ต่อเนื่อง 5 s; clear ≤43°C |
| Weight | ปิด default; เมื่อ explicit arm ใช้ change ≥0.05 kg, clear ≤0.025 kg นาน 300 ms |
| Orientation | ปิด default; เมื่อเปิดใช้ tilt ≥20° นาน 1 s, reset ≤10° นาน 300 ms |

สถานะ `NORMAL → ACTIVE → RECOVERY → NORMAL` ส่ง active/clear ครั้งเดียวต่อ incident; ขยับระหว่าง recovery เริ่มนับใหม่ หากข้อมูล invalid/stale หรือ gap >100 ms จะล้าง detection history/ยกเลิก recovery แต่ไม่ clear incident การตัดสินเป็นขั้น 500 ms และต้องเก็บ window ใหม่หลัง clear; `4/4 abnormal` ระหว่าง incident จึงไม่ได้ส่ง alert ซ้ำ

Tamper buzzer ดังตลอด ACTIVE/RECOVERY จน clear หรือ mute ด้วย `x`/MQTT `off`; mute ไม่ล้าง incident และไม่ดังกลับในเหตุเดิม Manual buzzer มี priority; alert อื่นใช้ beep 1 s/cooldown 10 s แยกจากการ publish event น้ำหนักต้องเปิด feature และ arm ด้วย fresh reference ผ่าน `armWeightMonitoring()` ก่อนตรวจ; authorized unlock จะ disarm และ lock ไม่ rearm เอง ไม่อนุมานว่าตู้มีของหรือล็อกอยู่

Serial แสดง Motion Data/Window/Coverage/State และ max sampling gap; active log แสดง accel/gyro **peak ของ window ที่ trigger** พร้อม threshold ไม่ใช่ค่าขณะพิมพ์ ส่วน clear แสดง state/time เปิด diagnostics ชั่วคราวได้ด้วย `MOTION_SAMPLE_DIAGNOSTICS` / `ACTUATOR_DIAGNOSTICS` (default 0)

MQTT ใช้ [Shared MQTT Contract](../SHARED_MQTT_CONTRACT.md): full status มี `shared-v1`, alert มี canonical name/source/severity และ timed beep ต้องส่ง `duration_ms` ส่วน Serial event names คงเดิม ดู [integration notes](docs/MQTT_CONTRACT.md)

## ข้อจำกัดเวลาและการตรวจจริง

Gravity filter อาจดูดซับความเร่งช้า/คงที่ และ sampling ที่ขาดอาจพลาดเหตุ Threshold ทั้งหมดยังเป็นค่าทดลอง ข้อมูลผิดปกติอาจทำให้ ACTIVE ค้างจนมีข้อมูลปกติหรือผู้ใช้ mute

Actuator ใช้ `millis()` และงด network I/O ระหว่าง solenoid pending/active หรือ timed beep แต่ยังมี synchronous DNS/TCP, MQTT read timeout ต่อ byte, I²C timeout 20 ms/transaction, HX711 internal wait เมื่อ fault, OneWire และ Serial blocking ตั้ง network timeout 1 s ไม่ใช่ upper bound ของทุก operation จึงไม่รับประกัน hard real-time shutdown; หากต้องตัดคอยล์แม้ firmware ค้างต้องมี hardware cutoff และ idle bias คำสั่ง `x` ไม่ใช่ hardware emergency stop

ผล automated tests และขั้นตอนตรวจ ESP32/เครือข่ายจริงอยู่ใน [คู่มือทดสอบ](docs/TESTING.md); build ผ่านไม่ยืนยัน timing, calibration หรือ detection accuracy ของฮาร์ดแวร์
