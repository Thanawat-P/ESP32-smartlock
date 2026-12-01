# Smart Locker — ESP32 Node

Firmware สำหรับ DOIT ESP32 DevKit V1 (ESP-WROOM-32) ใช้ PlatformIO `espressif32@6.12.0` กับ Arduino Core 2.0.17

## เริ่มใช้งาน

รันจาก `smart-locker/node/` แล้วเปลี่ยนชื่อหลัง `-e` ตามงานที่ต้องการ บอร์ดใหม่เริ่มที่ `board_test`

```sh
pio run -e board_test -t upload
pio device monitor -e board_test -b 115200
```

ปิด Serial Monitor ก่อน upload ถ้าไม่มีคำสั่ง `pio` ให้ใช้ PlatformIO Terminal หรือ `~/.platformio/penv/bin/pio` ถ้ามีหลายบอร์ดให้ดูพอร์ตด้วย `pio device list`

| Environment | ใช้ทำอะไร |
| --- | --- |
| `locker_gateway_compat` (default) | เชื่อม Raspberry Pi Gateway ปัจจุบัน |
| `offline_locker_full` | ทดสอบ sensors, alerts และคำสั่ง Serial พร้อมกันแบบ offline |
| `locker_full` | ใช้ MQTT แบบ shared-v1 ตาม [Shared MQTT Contract](../SHARED_MQTT_CONTRACT.md) |
| `board_test` | ดูข้อมูลบอร์ดและ heartbeat ทุก 2 s |
| `hx711_test` | ดู raw counts สำหรับคาลิเบรต |
| `mpu6050_test` | ดู accel และ gyro |
| `ky001_test` | ดูอุณหภูมิ DS18B20 |
| `buzzer_test` | ทดสอบ passive buzzer |
| `solenoid_test` | เปิด Relay 500 ms แล้วพัก 5 s วนซ้ำ |

การตั้ง Wi-Fi/MQTT, คำสั่ง Gateway และวิธีตรวจปัญหาอยู่ใน [คู่มือทดสอบ](docs/TESTING.md)

## ต่อสาย

| อุปกรณ์ | GPIO |
| --- | --- |
| HX711 | DOUT → 32, SCK → 33 |
| MPU6050 (`0x68`) | SDA → 21, SCL → 22 |
| KY-001 / DS18B20 | DATA → 25 |
| Passive buzzer / driver | Control → 26 |
| Relay / solenoid driver | IN → 27 |

ปิดไฟก่อนแก้สาย ใช้สัญญาณ 3.3 V และต่อ GND ให้ถูกตามวงจร DS18B20 ต้องมี pull-up DATA ไป 3.3 V ประมาณ 4.7 kΩ หากโมดูลไม่มี Solenoid ใช้ไฟภายนอกตามสเปกผ่าน driver พร้อมวงจรป้องกันแรงดันย้อน ดูค่าขาและการตั้งค่าใน [config.h](include/config.h)

## คำสั่ง Serial

พิมพ์หนึ่งตัวอักษรแล้วกด Enter หลัง `System Ready!`

| คำสั่ง | ผล |
| --- | --- |
| `b` | Buzzer ดัง 250 ms |
| `s` | ปลดล็อกได้สูงสุด 5 s ในโหมดเดโม Gateway หรือ 500 ms ในโหมด pulse ปกติ |
| `x` | ตัดไฟ Relay เป็น LOW ให้สลักกลับสู่ตำแหน่งพร้อมล็อก และหยุด buzzer |
| `h` | แสดงคำสั่ง |

## การอ่านค่าและแจ้งเตือน

HX711 ใช้ `(raw - 9247) / 5509.3939` ได้หน่วย kg โดยไม่ tare ตอนเปิดเครื่อง ค่า calibration เบื้องต้นมาจากขวดประมาณ 0.440 kg ถ้า raw ต่ำกว่า offset เล็กน้อยตอนชั่งว่าง จะได้ `0 kg` ทั้งใน Serial และ MQTT ส่วน raw ที่อ่านได้ 0 พอดีจะถูกปฏิเสธ เพราะชุดนี้เคยอ่านได้ 0 ค้างตอนสัญญาณมีปัญหา ใช้ `hx711_test` ดู raw สำหรับคาลิเบรต

วาง MPU6050 ให้นิ่งตอนเปิดเครื่องเพื่อเก็บ baseline การแจ้งเตือน tamper ต้องพบการเคลื่อนไหวผิดปกติต่อเนื่อง และ buzzer ดังจนเหตุจบหรือกด `x` เพื่อปิดเสียง แจ้งเตือนอุณหภูมิที่ 45°C ต่อเนื่อง 5 s ส่วน alert น้ำหนักและการเอียงปิดไว้โดยค่าเริ่มต้น
