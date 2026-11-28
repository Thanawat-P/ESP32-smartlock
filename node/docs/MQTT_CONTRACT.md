# MQTT contract — proposed v1

เอกสารอ้างอิงสำหรับ gateway/backend ยังต้องตกลง schema กับทีมและตรวจบน ESP32/Pi จริง ไม่มี implementation ของทีมอื่นใน repository ให้เทียบ ขั้นตอน broker/ทดสอบอยู่ [TESTING.md](TESTING.md); hardware, calibration และเงื่อนไข local alerts อยู่ [README](../README.md#sensor-และ-local-alerts)

## ระบบและ compatibility

`Sensors → ESP32 → Mosquitto → gateway → backend/frontend` คำสั่งย้อนกลับตามเส้นทางเดิม Broker ส่งต่อ message; gateway ตรวจสิทธิ์ผู้สั่ง/เวลาและ deduplicate events ส่วน ESP32 ตรวจคำสั่งและสั่ง GPIO **ไม่มี physical lock feedback** Backend ควรเก็บ Unix/UTC receipt time แยกจาก device uptime

รักษา topics, telemetry fields/หน่วย และ action เดิม; เพิ่ม motion diagnostics โดย consumer ต้องยอมรับ unknown fields **Breaking change:** `{"action":"unlock"}` อย่างเดียวใช้ไม่ได้ ต้องมี ID/session/TTL เพื่อป้องกัน replay ส่วน alert/ACK/status v1, identity ของแต่ละตู้ และ policy event history/สิทธิ์ผู้สั่ง ต้องตกลงกับทีมก่อน integration

Logical identity คือ `device_id="ESP32_LOCKER_01"`, `locker_id="01"` Network client ID มี MAC ต่อท้ายให้ไม่ชนกัน แต่ topic/identity ไม่เปลี่ยนตาม MAC จึงห้ามใช้ค่าเดิมควบคุมหลายตู้แยกกัน

## Topics

ทุก publish/subscribe ใช้ **QoS 0** PubSubClient `publish()==true` ไม่ใช่ broker/application acknowledgement และ `subscribe()==true` ยืนยันเพียงการส่ง SUBSCRIBE ไม่เปิด SUBACK ให้ตรวจสิทธิ์ผ่าน API นี้

| Topic | ผู้ส่ง → ผู้รับ | ความถี่ | Retain |
| --- | --- | --- | --- |
| `locker/01/weight` | ESP32 → gateway | 1000 ms เมื่อ valid/fresh | false |
| `locker/01/temperature` | ESP32 → gateway | 1000 ms เมื่อ valid/fresh | false |
| `locker/01/motion` | ESP32 → gateway | 1000 ms เมื่อ valid/fresh | false |
| `locker/01/status` | ESP32/broker LWT → gateway | Connect, event, ทุก 5000 ms / connection lost | true¹ |
| `locker/01/command` | Authorized gateway → ESP32 | ตามคำสั่ง | **ต้อง false** |
| `locker/01/alert` | ESP32 → gateway | หนึ่ง event ต่อ transition | false |
| `locker/01/ack` | ESP32 → gateway | ตามการประมวลผลคำสั่ง | false |

¹ Online snapshot/LWT ใช้ retain; legacy `{"status":"unlock_commanded"}` / `{"status":"lock_commanded"}` ใช้ false และไม่ใช่สถานะกลอนจริง Interval เป็น best-effort; telemetry ข้ามรอบที่ actuator busy/ข้อมูล stale และไม่เก็บย้อนหลัง ไม่ส่ง diagnostics ที่ sampling rate 50 Hz

## Fields และหน่วย

Telemetry แต่ละ topic ต้องมี `device_id` (string), `timestamp` (uint32) พร้อม fields เดิมของตน:

| Topic / fields | Type / ความหมาย |
| --- | --- |
| weight: `weight_kg` | number, kg; serialize 9 significant digits รักษา float precision |
| temperature: `temperature_c` | number, °C |
| motion: `ax`, `ay`, `az`, `magnitude` | number, m/s² รวมแรงโน้มถ่วง; magnitude ของ acceleration |
| motion: `vibration_score` | number, m/s²; `abs(magnitude - 9.80665)` ไม่ใช่ dynamic acceleration |

Invalid/stale จะงดส่ง ไม่แทนด้วย zero; weight ติดลบยังส่งได้ Motion optional additions: `gx/gy/gz`, `gyro_magnitude` (number, rad/s), `dynamic_accel` (number, m/s² หรือ null เมื่อ filter ไม่พร้อม), `abnormal_windows` (integer 0–4), `baseline_ready` (boolean), `tamper_state` (`NORMAL`/`ACTIVE`/`RECOVERY`) รุ่นนี้ไม่ส่ง tilt angle

Status online, alert และ ACK เพิ่ม `schema_version:1` (integer), `locker_id` (string), `boot_id` (16 hex characters เปลี่ยนทุกบูต) และ `timestamp` (uint32) **timestamp คือ millis uptime ms, rollover ~49.7 วัน ไม่ใช่ Unix epoch** Telemetry/status ใช้เวลารายงาน, alert ใช้เวลาเกิดเหตุ, ACK ใช้เวลาประมวลผล

Online status เพิ่ม `command_session` (string nonce ใหม่ทุก connection attempt), `tamper_state`, `temperature_alert/weight_alert` (boolean), `motion_valid/weight_valid/temperature_valid` (boolean), `outbox_dropped/publish_failures` (counters ต่อบูต) Availability คือ cache valid/fresh ภายใน MPU 100 ms, HX711 500 ms, DS18B20 2500 ms ไม่ยืนยันสาเหตุทางไฟฟ้า LWT มีเฉพาะ status/device/boot; broker ตรวจพบตาม connection/keepalive ไม่ใช่เวลาตายที่แม่นยำ

## Command envelope

JSON object ไม่เกิน 768 bytes ต้องมี:

| Field | Type / ข้อกำหนด |
| --- | --- |
| `command_id` | string 1–48 ตัว `[A-Za-z0-9_-]`, unique ต่อ operation |
| `session` | string ตรงกับ current `command_session` |
| `issued_at_ms` | uint32 device uptime จาก fresh status บวก elapsed time ที่ gateway; ห้ามใช้ Unix time |
| `ttl_ms` | uint32, 1–10000 ms; test tool ใช้ 5000 ms |
| `action` | string `unlock`, `lock`, `buzzer` |
| `state` | string `on`/`off`, จำเป็นเฉพาะ buzzer |

Gateway ต้องเริ่มจาก **fresh non-retained online status** ไม่ใช้ retained status ที่ไม่ทราบอายุ Retry operation เดิมใช้ envelope เดิม ห้ามเปลี่ยน ID/issued time เพื่อหลบ dedup หรือ retry unlock อัตโนมัติเมื่อไม่เห็น ACK

- ตรวจ unsigned elapsed รองรับ rollover; future/expired ถูกปฏิเสธ เก็บ 32 IDs จน TTL หมด รวม unknown/busy commands ที่ envelope ผ่าน; ไม่ evict live ID ถ้าเต็มปฏิเสธ `dedup_capacity`
- Reconnect เปลี่ยน session/ล้าง cache; reboot เปลี่ยน boot/session จึงปฏิเสธ envelope เดิม ไม่มี persistent dedup หรือ exactly-once guarantee
- **Callback ไม่เปิด retain flag** จึงกัน old-session/expired/duplicate ได้ แต่ current-session retained command ที่ยัง valid อาจทำงานหนึ่งครั้ง ผู้ส่งต้อง `retain=false` และล้าง retained command เก่าก่อนทดสอบ
- Nonce ไม่ใช่ authorization ใช้ auth/ACL บน trusted LAN; firmware ยังไม่มี TLS ห้ามเปิด broker สู่ Internet

`unlock` เข้าคิว pulse หลัง callback จบ, busy/cooldown ไม่ต่อเวลา; `lock` สั่ง relay inactive; `buzzer on` ดังต่อเนื่องจน `off` รายละเอียด pulse/hold/manual priority และการพัก network อยู่ [README](../README.md#การต่อสายและ-actuator) โดยเฉพาะ **Serial hold ใช้ remote lock หยุดไม่ได้**

## ACK และ alerts

ACK มี metadata + `command_id/action/status/reason` (string), `physical_confirmed:false` ไม่มี `received` แยก; accepted/rejected หมายถึง parser ประมวลผลแล้ว malformed payload อาจมี ID/action ว่าง

| ACK status | ความหมาย / reason |
| --- | --- |
| `accepted` | unlock: `queued`; lock/buzzer: `output_commanded` |
| `started` | Unlock observer เห็น relay active: `relay_active` |
| `completed` | Pulse จบ: `pulse_finished`; lock/buzzer สั่ง output แล้ว: `output_commanded` |
| `cancelled` | Pending/pulse ถูกหยุดก่อน deadline: `stopped_before_deadline` |
| `rejected` | ไม่สั่ง output; validation/gate/busy ไม่ผ่าน |

Rejected reasons: `invalid_json`, `invalid_command_id`, `wrong_session`, `invalid_expiry`, `expired_or_future`, `duplicate`, `dedup_capacity`, `unknown_action`, `invalid_buzzer_state`, `solenoid_disabled`, `buzzer_disabled`, `busy_or_cooldown` ACK ระหว่าง pulse ค่อยส่งหลัง I/O ปลอดภัย; arrival time ไม่ใช่ GPIO transition และ completed ไม่ยืนยันว่ากลอนขยับ

Alert มี metadata + `event_id` (counter ต่อบูต), `event`/`state` (string, active/clear), `value/threshold` (number), `unit` (string) ยกเว้น sensor_failure ตามตาราง Dedup ด้วย `(device_id,boot_id,event_id)`

| Event | value / threshold / unit | หมายเหตุ |
| --- | --- | --- |
| `sustained_shake` | Abnormal subwindow count / configured count / `abnormal_subwindows` | เพิ่ม `accel_peak` m/s², `gyro_peak` rad/s; RECOVERY อยู่ใน status ไม่ใช่ active event ซ้ำ |
| `orientation_change` | Angle / configured angle / `deg` | Feature ปิด default |
| `high_temperature` | Temperature / configured threshold / `C` | Confirm/clear ตาม local hysteresis |
| `weight_change` | Absolute weight change / configured threshold / `kg` | ปิด default; ต้อง explicit arm |
| `sensor_failure` | ไม่มี value/threshold/unit | เพิ่ม `sensor` (mpu6050/hx711/ds18b20), `reason:"invalid_or_stale"`; grace 3 s แล้วส่ง active/clear ตาม availability; ไม่สั่งเสียงเอง |

Local detection ส่งหนึ่ง active และหนึ่ง clear ต่อ incident แยกจาก buzzer cooldown เงื่อนไข/threshold อยู่ใน README; automatic alerts ไม่สั่ง solenoid

## Offline delivery และ reconnect

Outbox RAM **16 messages ร่วม alert/ACK/legacy result**, body ≤767 bytes; เต็มทิ้งเก่าสุด, serialize เกินก็ drop และเพิ่ม `outbox_dropped` เก็บ occurrence timestamp/FIFO; reboot แล้วหาย Flush ครั้งละหนึ่ง message ต่อ loop, publish false ไม่ pop แต่ true ยังไม่รับประกัน delivery

Reconnect ส่ง **retained current snapshot ก่อน historical outbox** Incident ที่จบระหว่าง offline จึงส่ง status NORMAL ก่อน history active/clear Consumer ใช้ snapshot เป็นสถานะปัจจุบันและ event เป็นประวัติ อย่าให้ historical active ทับ current state; overflow อาจทำให้ clear หาย ไม่มี lossless/exactly-once guarantee

Wi-Fi retry ≥10 s; MQTT หนึ่ง synchronous attempt ต่อรอบ retry ≥5 s หลัง attempt จบ, clean session และส่ง subscription ใหม่ Keepalive 15 s, packet buffer 1024 bytes, TCP/CONNACK/socket-read timeout 1 s; buffer allocation fail ปิด MQTT ให้ local loop เดินต่อ ข้อจำกัด synchronous calls/hard real-time อยู่ [README](../README.md#ข้อจำกัดเวลาและการตรวจจริง)

## JSON examples

ต่อไปนี้มาจาก production serializer ใน [verify_mqtt.py](../test/verify_mqtt.py) ด้วย mocked clock/sensor/network คนละ fixture ไม่ใช่ข้อมูลฮาร์ดแวร์หรือ nonce ที่ใช้สั่งบอร์ดจริง ACK แสดง accepted หนึ่งตัวอย่าง; stage อื่นใช้ schema เดียวกันตามตารางข้างบน

locker/01/weight

```json
{"device_id":"ESP32_LOCKER_01","weight_kg":0.123456702,"timestamp":0}
```

locker/01/temperature

```json
{"device_id":"ESP32_LOCKER_01","temperature_c":25.5,"timestamp":0}
```

locker/01/motion

```json
{"device_id":"ESP32_LOCKER_01","ax":0,"ay":0,"az":9.3,"magnitude":9.3,"vibration_score":0.50665,"timestamp":0,"gx":0.1,"gy":0.2,"gz":0.3,"dynamic_accel":null,"gyro_magnitude":0.374166,"abnormal_windows":0,"baseline_ready":false,"tamper_state":"NORMAL"}
```

locker/01/command

```json
{"command_id":"pulse-1","action":"unlock","session":"0000008200000083","issued_at_ms":0,"ttl_ms":5000}
```

locker/01/ack

```json
{"schema_version":1,"device_id":"ESP32_LOCKER_01","locker_id":"01","boot_id":"0000008000000081","timestamp":0,"command_id":"pulse-1","action":"unlock","status":"accepted","reason":"queued","physical_confirmed":false}
```

locker/01/status (LWT)

```json
{"status":"offline","device_id":"ESP32_LOCKER_01","boot_id":"0000009e0000009f"}
```

locker/01/status

```json
{"schema_version":1,"device_id":"ESP32_LOCKER_01","locker_id":"01","boot_id":"0000009e0000009f","timestamp":1000,"status":"online","command_session":"000000a2000000a3","tamper_state":"NORMAL","temperature_alert":false,"weight_alert":false,"motion_valid":false,"weight_valid":false,"temperature_valid":false,"outbox_dropped":0,"publish_failures":0}
```

locker/01/alert (sustained_shake)

```json
{"schema_version":1,"device_id":"ESP32_LOCKER_01","locker_id":"01","boot_id":"000000a4000000a5","timestamp":123,"event_id":1,"event":"sustained_shake","state":"active","value":3,"threshold":3,"unit":"abnormal_subwindows","accel_peak":0,"gyro_peak":0}
```

locker/01/alert (sensor_failure)

```json
{"schema_version":1,"device_id":"ESP32_LOCKER_01","locker_id":"01","boot_id":"000000ac000000ad","timestamp":3000,"event_id":3,"event":"sensor_failure","reason":"invalid_or_stale","sensor":"mpu6050","state":"active"}
```
