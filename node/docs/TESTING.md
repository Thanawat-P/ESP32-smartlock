# ทดสอบ ESP32 และ Gateway

## เชื่อม Gateway

ใช้ `locker_gateway_compat` กับ Raspberry Pi Gateway ปัจจุบัน ตั้งค่า Wi-Fi และ MQTT ใน `include/secrets.h` โดยเริ่มจาก [template](../include/secrets.example.h) หากยังไม่มีไฟล์ ตั้ง `MQTT_BROKER` เป็น IP ของ broker ที่ ESP32 เข้าถึงได้ ใช้บัญชี `node01` สำหรับ ESP32 และ `gateway` สำหรับ Pi ตาม [ACL ตัวอย่าง](../tools/mqtt/acl.example) เก็บไฟล์รหัสผ่านและ secrets ไว้ในเครื่อง

ก่อนทดสอบคำสั่ง ให้ถอดโหลด solenoid หยุด simulator ที่ใช้ locker เดียวกัน และล้าง retained command เก่าที่ broker จากนั้นรันจาก `smart-locker/node/`

```sh
pio run -e locker_gateway_compat -t upload
pio device monitor -e locker_gateway_compat -b 115200
```

รอ `MQTT connected` แล้วเปิดอีก terminal เพื่อติดตาม ACK ใช้ `LOCKER_BROKER_IP` และ `MQTT_PASS` ที่ตั้งไว้ในเครื่อง

```sh
mosquitto_sub -h "$LOCKER_BROKER_IP" -p 1883 \
  -u gateway -P "$MQTT_PASS" -t 'locker/01/ack' -v
```

ส่งคำสั่งไปที่ `locker/01/command` โดยใช้ `command_id` ใหม่ทุกครั้งและส่งแบบไม่ retain

```sh
mosquitto_pub -h "$LOCKER_BROKER_IP" -p 1883 \
  -u gateway -P "$MQTT_PASS" -t 'locker/01/command' -q 1 \
  -m '{"command_id":"lock_test_001","action":"lock"}'
```

| `action` | ผลที่คาด | `lock_state` ใน ACK |
| --- | --- | --- |
| `lock` | GPIO27 LOW ตัดไฟให้สลักกลับสู่ตำแหน่งพร้อมล็อก | `lock_commanded` |
| `unlock` | GPIO27 HIGH ให้หัวน็อตยื่นและสลักหด กลับ LOW เมื่อได้รับ `lock` หรือครบ 5 s | `unlock_commanded` ตอนเริ่มจ่ายไฟ |
| `buzzer` | ดัง 250 ms เมื่อส่งโดยไม่ระบุ `state` | `unknown` |

ตอนบูต GPIO27 เป็น LOW โหมดเดโม `locker_gateway_compat` รับ `lock` หรือ Serial `x` ระหว่างจ่ายไฟได้ หากตรวจพบว่าเครือข่ายหลุดระหว่างการปลดล็อกที่สั่งจาก Gateway จะตัดไฟ ตัวจับเวลาแยกใน ESP32 ตัดไฟเมื่อครบ 5 s แม้ loop หลักกำลังรอเครือข่าย หลังตัดไฟจะพัก 5 s ก่อนปลดล็อกใหม่ และคำสั่งซ้ำไม่ต่อเวลา

ACK `success:true` พร้อม `unlock_commanded` รายงานว่าเริ่มจ่ายไฟแล้วและยังส่ง `physical_confirmed:false` ตามเดิม เวลา 5 s เริ่มนับจากการสั่งขาใน ESP32 และใช้สำหรับเดโม ควรทดสอบกับ Pi ว่าจังหวะขึ้นสถานะบนหน้าจอยังเหลือเวลาเปิดบานเพียงพอ

Gateway รุ่นนี้ไม่มี expiry ในคำสั่ง ESP32 กัน ID ซ้ำด้วยหน่วยความจำ 32 รายการล่าสุดใน boot เดียว หากไม่ได้ ACK ให้ตรวจสถานะจริงก่อนส่งคำสั่งใหม่ หน้าเว็บอาจยังแสดง `unknown` เพราะ Gateway เดิมไม่ได้อัปเดตสถานะกลอนจาก ACK

## ตรวจปัญหาฮาร์ดแวร์

| อาการ | วิธีแยกสาเหตุ |
| --- | --- |
| MPU6050 ขึ้น `i2cWriteReadNonStop returned Error -1` ตอนเริ่มหรือจบ pulse | ปิดไฟและถอดโหลด solenoid จาก Relay แล้วทดสอบใหม่ ถ้า error หาย ให้ตรวจไฟเลี้ยงและวงจรป้องกันแรงดันย้อนของ solenoid ถ้ายังขึ้น ให้ใช้ `mpu6050_test` และตรวจ SDA/SCL, ไฟเลี้ยง, GND |
| HX711 ขึ้น `unavailable/stale` หรือชั่งแล้วน้ำหนักค้าง | ใช้ `hx711_test` ดู raw ตอนวางและยกน้ำหนัก ถ้าค้าง 0 หรือไม่พร้อมอ่าน ให้ตรวจสายและไฟก่อนคาลิเบรต |
| HX711 คลาดตอนว่าง | เก็บช่วงว่างและช่วงวางมวลที่ชั่งจริงแยกกัน แล้วคำนวณ `factor = (loaded_mean - empty_mean) / reference_kg` |

ดูขา GPIO และคำสั่งอัปโหลดโปรแกรมทดสอบใน [README](../README.md)

## ทดสอบด้วยซอฟต์แวร์

ใช้ Python 3 และ clang++ การ build `locker_full` ติดตั้ง ArduinoJson ในตำแหน่งที่ชุดทดสอบใช้

```sh
pio run -e locker_full -e locker_gateway_compat
python3 test/verify_gateway_compat.py
python3 test/verify_nonblocking.py
python3 test/verify_sensor_sampling.py
python3 test/verify_alerts.py
python3 test/verify_mqtt.py
python3 test/verify_mqtt_tool.py
python3 test/verify_broker.py
```

Smoke test จำลอง GPIO และเครือข่ายเพื่อตรวจ pulse, cooldown และ ACK ส่วน `verify_broker.py` ต้องใช้ Mosquitto ในเครื่อง

ถ้าต้องตรวจ broker แบบ loopback ใช้ `python3 tools/mqtt/start_broker.py` ตามด้วย `python3 scripts/mqtt_test.py --self-test` แล้วหยุดด้วย `python3 tools/mqtt/start_broker.py --stop` เครื่องมือ `mqtt_test.py` ใช้ส่งคำสั่งกับ `locker_full` แบบ shared-v1 ตาม [contract](../../SHARED_MQTT_CONTRACT.md) สำหรับโหมด Gateway ใช้คำสั่งด้านบน
