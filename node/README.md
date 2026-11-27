# Smart Locker — ESP32 Node

Firmware สำหรับ **DOIT ESP32 DevKit V1 (ESP-WROOM-32)** ใช้ PlatformIO `espressif32@6.12.0`, Arduino Core 2.0.17 และ C++17 โดยใช้ flash/partition เริ่มต้นของบอร์ด

## เริ่มใช้งาน

เปิดโฟลเดอร์ `smart-locker/node/` ใน VS Code พร้อม PlatformIO แล้วรันคำสั่งจากโฟลเดอร์นี้:

```sh
pio run -e offline_locker_full                 # Build
pio run -e offline_locker_full -t upload       # Upload
pio device monitor -e offline_locker_full -b 115200
```

ปิด Serial Monitor ก่อน upload ทุกครั้ง หากหา `pio` ไม่เจอ ใช้ PlatformIO terminal หรือแทนด้วย `~/.platformio/penv/bin/pio` บนเครื่องที่ติดตั้งไว้ในตำแหน่งนี้ หากมีหลายบอร์ด ใช้ `pio device list` แล้วระบุ `--upload-port PORT` สำหรับ upload หรือ `--port PORT` สำหรับ monitor

## เลือกโปรแกรมทดสอบ

เปลี่ยนชื่อหลัง `-e` ในคำสั่งด้านบนตามตาราง แต่ละครั้งต้อง upload ใหม่เพื่อเปลี่ยนโปรแกรมบนบอร์ด

| Environment | การทำงาน |
| --- | --- |
| `board_test` | ตรวจ chip, CPU, flash, PSRAM และ heartbeat ทุก 2 วินาที โดยไม่ใช้ sensor หรือ Wi-Fi |
| `hx711_test` | อ่าน HX711 เป็น raw counts |
| `mpu6050_test` | อ่าน Accel (m/s²) และ Gyro (rad/s) |
| `ky001_test` | อ่านอุณหภูมิ DS18B20 (°C) |
| `buzzer_test` | เล่นทำนองทดสอบ passive buzzer |
| `solenoid_test` | สั่ง relay ทำงาน 500 ms แล้วพัก 5 วินาที วนซ้ำ |
| `offline_locker_full` | อ่าน sensor รวมผ่าน Serial และรับคำสั่งทดสอบ actuator โดยไม่ใช้ Wi-Fi/MQTT |
| `locker_full` | ส่งค่า sensor ผ่าน MQTT และรับคำสั่ง actuator ผ่าน MQTT/Serial |

ค่าเริ่มต้นใน `platformio.ini` คือ `default_envs = offline_locker_full` ให้มีบรรทัด `default_envs` ที่ไม่ใช่ comment เพียงบรรทัดเดียว ไม่ต้องแก้ `ENABLE_NETWORK` เพื่อสลับโหมด สำหรับบอร์ดที่ยังไม่เคยตรวจ ให้เริ่มด้วย `board_test` โดยถอดอุปกรณ์ภายนอกก่อน

## การต่อสาย

ใช้หมายเลข **GPIO** ไม่ใช่ลำดับขาบน header ค่าทั้งหมดกำหนดใน `include/config.h`

| อุปกรณ์ | สัญญาณ → GPIO |
| --- | --- |
| HX711 | DOUT → 32, SCK → 33 |
| MPU6050 | SDA → 21, SCL → 22; I2C address `0x68` |
| KY-001 / DS18B20 | DATA → 25 |
| Passive buzzer / driver | สัญญาณควบคุม → 26 |
| Relay / solenoid driver | IN → 27 |

- ปิดไฟก่อนแก้สาย ใช้โมดูล sensor ที่รองรับไฟเลี้ยงและ logic 3.3V พร้อม GND ร่วม ห้ามป้อน 5V เข้า GPIO
- DS18B20 ใช้ไฟเลี้ยงแบบสามสาย และ pull-up DATA ไป 3V3 ประมาณ 4.7 kΩ หากโมดูลไม่มีให้
- Relay และ buzzer driver ต้องรับสัญญาณ 3.3V ได้ ใช้ไฟเลี้ยงตามสเปกโมดูล ส่วน solenoid ต้องมีแหล่งจ่ายภายนอกและวงจรป้องกันแรงดันย้อน ห้ามจ่ายไฟ solenoid จาก GPIO หรือขา 3V3
- Relay ปัจจุบันใช้ **HIGH = ทำงาน, LOW = หยุด** ตามโปรแกรมเดิมที่ผู้ใช้รายงานว่าทำงานได้ ควรมี external pull-down ให้หยุดระหว่าง reset และตรวจ polarity ใหม่เมื่อเปลี่ยนโมดูล

## ทดสอบ actuator ในโหมดรวม

ทั้ง `offline_locker_full` และ `locker_full` รับคำสั่งหลังแสดง `System Ready!` พิมพ์หนึ่งตัวอักษรแล้วกด **Enter**:

| คำสั่ง | การทำงาน |
| --- | --- |
| `b` | Buzzer ดัง 2 kHz นาน 250 ms แล้วหยุด |
| `s` | Solenoid ทำงาน 500 ms แล้วหยุด |
| `x` | ปิด buzzer และสั่ง relay กลับระดับหยุด |
| `h` | แสดงคำสั่ง |

ไม่มีการสั่งเสียงหรือ solenoid อัตโนมัติตอนเปิดโปรแกรมรวม ระหว่าง pulse จะพักการอ่าน sensor ชั่วคราว ในโหมด online การรอ Wi-Fi/MQTT อาจทำให้รับคำสั่งช้า จึงไม่ควรใช้ `x` เป็น emergency stop

ปัจจุบัน `ENABLE_BUZZER`, `ENABLE_ACTUATORS` และ `SOLENOID_POLARITY_VERIFIED` เป็น `1` ตั้ง gate ของอุปกรณ์เป็น `0` ใน `config.h` เพื่อปิดใช้งาน; ขาจะเป็น INPUT และ relay ต้องมีวงจรกำหนดระดับ idle ภายนอก การเปิด solenoid ขณะ polarity flag เป็น `0` จะไม่ผ่านการคอมไพล์

## เชื่อม Wi-Fi / MQTT

ใช้ `locker_full` และคัดลอก `include/secrets.example.h` เป็น `include/secrets.h` หากยังไม่มี จากนั้นตั้งค่าในเครื่อง:

- `WIFI_SSID`: ชื่อ Wi-Fi 2.4 GHz
- `WIFI_PASSWORD`: รหัสผ่าน Wi-Fi
- `MQTT_BROKER`: IP ของเครื่องที่รัน broker; port ปัจจุบันคือ `1883`

บันทึกแล้ว upload ใหม่ หากขึ้น `Connecting to WiFi.....` ให้ตรวจ Wi-Fi หากขึ้น `Connecting to MQTT...` ซ้ำ ให้ตรวจ broker และเครือข่าย ไฟล์ credential ถูก ignore โดย Git ห้าม commit credentials หรือ firmware ที่มีข้อมูลเหล่านี้

Topics อยู่ใต้ `locker/01/` ดู payload และคำสั่งที่ `include/mqtt_handler.h` ค่า timestamp เป็น uptime หน่วย ms และสถานะ lock เป็นผลการสั่งงาน ไม่ใช่สถานะที่วัดจากตัวล็อกจริง

## สถานะที่ควรทราบ

- **HX711 ยังไม่ calibrated:** โหมด offline แสดง raw counts เท่านั้น ส่วน online ยังไม่ส่ง `weight_kg` จนกว่าจะตั้ง offset/factor ที่วัดจริงและเปิด `HX711_CALIBRATED` ไม่มี auto-tare ตอนเปิดบอร์ด
- Build ผ่านทั้ง 8 environments ล่าสุดวันที่ 2026-11-27 พร้อมตรวจ logic ด้วย GPIO/Serial จำลอง ผล build ไม่ยืนยันการทำงานของฮาร์ดแวร์จริง
- ก่อนใช้งานรวม ให้ตรวจคำสั่ง actuator, พฤติกรรมตอน reset, calibration และการส่งข้อมูล MQTT กับอุปกรณ์จริง
