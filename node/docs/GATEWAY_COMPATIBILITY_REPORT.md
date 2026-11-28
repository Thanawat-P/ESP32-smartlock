# Gateway compatibility patch

Branch `feature/gateway-compatibility`, ESP32 baseline `9aa7d36`; [Gateway source](https://github.com/GuyThanakornKhuntamanee/Lockly_IoT_TermProject_Implement/blob/1935cdfaf5a4c6e2b44874b6370202791d196499/gateway/app/mqtt.py#L183) ตรวจที่ `1935cdfaf5a4c6e2b44874b6370202791d196499` ไม่มี Gateway modifications และ branch เดิม `feature/mqtt-integration` ยังอยู่ที่ baseline

## Changed files

- `platformio.ini`: เพิ่ม online environment `locker_gateway_compat` โดย inherit board/libraries/source filter เดิม
- `include/config.h`: `MQTT_LEGACY_COMPAT` default0; environment ใหม่เลือก1 ชัดเจน `locker_full` ยังเป็น shared-v1
- `include/mqtt_handler.h`: legacy parser/terminal ACK, same-boot recent-ID cache, connection-scoped results, non-retained status และ active-only alert notifications
- `test/verify_gateway_compat.py`: focused native smoke ใช้ production firmware กับ existing mocked GPIO/network/clock infrastructure
- `docs/GATEWAY_COMPATIBILITY_REPORT.md`: รายงานนี้

## Compatibility changes

รับ `{"command_id":"...","action":"unlock|lock|buzzer"}` โดยไม่ต้องมี session/issued_at_ms/ttl_ms ใน mode นี้เท่านั้น ID validation คงเดิม รับเฉพาะ id/action และ optional buzzer state; unknown fields รวม partial/full shared envelopes ถูก reject ไม่ fallback การรับ ID ซ้ำไม่สั่ง output หรือ ACK ซ้ำ เก็บ 32 validated IDs ล่าสุดข้าม reconnect ใน boot เดียวกัน; เต็มแล้ว evict เก่าสุด

ส่งเฉพาะ terminal ACK: `command_id`, `success`, `lock_state`, `physical_confirmed:false` พร้อม diagnostic metadata; unlock/lock success ใช้ `unlock_commanded`/`lock_commanded`, buzzer ใช้ `unknown` หลัง local execution จบ Rejection ที่ไม่เคยสั่ง output ส่ง success:false/error แต่ duplicate/cancellation ที่ outcome อาจกำกวมไม่ส่ง false success/failure ให้ Gateway timeout6 s และไม่ retry ไม่มี commanded status ซ้ำไป resolve future อีกรอบ ทิ้ง unsent ACK/operation observers เมื่อ connection เปลี่ยน ไม่ replay historical command results

Buzzer ไม่มี state หรือ state:on เป็น local timed beep250 ms; state:off ยัง mute ได้ ไม่ใช้ continuous ON ใน legacy mode ไม่แย่ง local alarm/owner เดิม Solenoid500 ms/cooldown5 s, GPIO, calibration, acquisition/validity, detectors, authentication, reconnect scheduler และ offline code ไม่เปลี่ยน

Status ใช้ marker `gateway-legacy` และ non-retained online/LWT; ล้าง retained status เดิมด้วย empty retained publish เมื่อ connect ส่วน alert คง canonical name/severity แต่ส่ง active notifications เท่านั้น เพราะ Gateway ไม่เข้าใจ clear lifecycle Local recovery/sound และ shared-v1 mode คงเดิม

## Verification budget

PASS — รัน build เพียงครั้งเดียว: `~/.platformio/penv/bin/pio run -e locker_gateway_compat` (28.70 s).

PASS — รัน focused smoke เพียงครั้งเดียว: `python3 test/verify_gateway_compat.py`; ครอบคลุม unlock/lock, terminal ACK, beep250 ms, duplicate ข้าม reconnect, invalid/shared-envelope rejection, cancellation uncertainty และไม่ replay unsent results ใช้ mocks ไม่มี real broker/actuator.

ไม่มี build อื่น, full regression, sensor/motion/broker suites, hardware test, upload หรือ physical activation

## Remaining limitations / readiness

- **พร้อมสำหรับ controlled live Raspberry Pi integration testing กับ Gateway baseline นี้ โดยไม่แก้ Gateway** หลังตั้ง broker/auth และทำ deployment cleanup ด้านล่าง ผล native/build ไม่ใช่ real Pi/hardware acceptance
- Legacy ไม่มี expiry/session replay protection; recent32 IDs หายเมื่อ reboot/evict ดังนั้น stale unseen/evicted commands อาจ execute ได้ ความปลอดภัยไม่เทียบเท่า shared-v1 และ callback แยก retain flag ไม่ได้ ต้องใช้ authenticated node01/gateway + ACL, ให้ broker operator ล้าง retained commands และหยุด competing simulators ก่อน live deployment/ต่อโหลด
- Gateway ไม่ update cached lock_state จาก ACK; UI อาจคง unknown แม้ command result สำเร็จ การส่ง commanded status เพิ่มเสี่ยง duplicate/uncorrelated completion จึงไม่ทำ ไม่มี physical lock confirmation และไม่มี software hard real-time cutoff
- Gateway รับ temperature เฉพาะ −10..80°C และ vibration0..10 จึง drop valid extremes บางค่า; ไม่ clamp/fabricate หรือแก้ sensor validity เพื่อหลบข้อจำกัด Gateway ไม่ใช้ health flags/alert lifecycle/dedup/history และ offline LWT ยัง refresh last_seen ได้ ต้องอ่าน UI/liveness อย่างระมัดระวัง
- shared-v1 test client เดิมตั้งใจไม่ผ่าน revision gate ของ mode นี้ ใช้ Gateway เดิมในการ integration ไม่แก้ actual secrets.h/credentials และไม่ commit/push

## Exact firmware / manual upload

เลือก **`locker_gateway_compat`** เท่านั้นหลังตั้ง private broker/auth และทำ deployment cleanup ข้างต้นแล้ว เริ่มโดยถอด actuator loads ก่อน คำสั่งนี้ **ไม่ได้รันในงานนี้**:

```sh
~/.platformio/penv/bin/pio run -e locker_gateway_compat -t upload
~/.platformio/penv/bin/pio device monitor -e locker_gateway_compat -b 115200
```
