# MQTT integration — shared-v1

**Protocol source of truth:** [SHARED_MQTT_CONTRACT.md](../../SHARED_MQTT_CONTRACT.md) ที่ repository root ใช้ไฟล์ตรงต้นฉบับที่ผู้ใช้ยืนยันว่าทั้งสองทีมอนุมัติแล้ว แม้หัวไฟล์ต้นฉบับยังเขียน proposed; หลักฐาน approval และ SHA-256 อยู่ใน [alignment report](MQTT_ALIGNMENT_REPORT.md) เอกสารนี้ไม่กำหนด schema อีกชุด

## การย้ายจาก firmware เดิม

- Gateway ต้องเห็น full live status ที่มี `contract_revision: "shared-v1"` ก่อนส่งคำสั่ง; retained/legacy status ไม่ใช่ command anchor
- คง command ID/session/TTL, ACK lifecycle และ `physical_confirmed:false` ไม่ใช้ `success`/`lock_state` บน wire และไม่ resolve จาก legacy status
- Bounded beep ใช้ `action:buzzer`, `state:on`, `duration_ms:250`; ถ้าไม่ส่ง duration ยังเป็น continuous ON ห้ามใช้แทน admin beep บน firmware เก่าที่ไม่มี revision gate
- Alert ใช้ canonical event + `source_event` + severity; detector/Serial event names เดิมยังอยู่
- น้ำหนักนอกช่วง shared contract เป็น invalid และงดส่ง ไม่ clamp/tare/แทนด้วยศูนย์; business weight limit อยู่ฝั่ง gateway แยกต่างหาก
- Serial `s` เปลี่ยนเป็น pulse มี deadline เช่นเดียวกับ MQTT unlock ไม่มี indefinite hold แล้ว

## จุดอ้างอิง implementation

| ส่วน | Source |
| --- | --- |
| GPIO, calibration, intervals, revision | [config.h](../include/config.h) |
| Shared measurement predicates / cache | [sensor_data.h](../include/sensor_data.h), [sensors.h](../include/sensors.h) |
| Wire serializers, validation, ACK, outbox/status | [mqtt_handler.h](../include/mqtt_handler.h) |
| Local detection / output timers | [alert_manager.h](../include/alert_manager.h), [actuators.h](../include/actuators.h) |
| Synthetic production golden payloads | [shared_v1_payloads.json](../test/fixtures/shared_v1_payloads.json) |
| Verification / manual deployment | [TESTING.md](TESTING.md) |

Golden payloads มาจาก native tests ของ production C++ กับ mocked clock/network/GPIO ไม่ใช่ข้อมูลหรือ live session IDs จากบอร์ดจริง ไม่มีการรับรอง physical lock state, hardware cutoff, lossless delivery หรือ hard real-time shutdown
