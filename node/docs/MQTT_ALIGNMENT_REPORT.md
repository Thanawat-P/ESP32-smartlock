# ESP32 MQTT alignment report — shared-v1

วันที่ 2026-11-28 — ผลนี้ครอบคลุมโค้ด ESP32, native/mock tests และ isolated broker เท่านั้น **ยังไม่ใช่ hardware หรือ Raspberry Pi end-to-end acceptance**

## Baseline และ approval

- Repository: `smart-locker`, branch `feature/mqtt-integration`, baseline `b3f37a0d1aa428487030e0014e440679ffb5cd6a`; tracked working tree สะอาดก่อน implementation ไม่มี user diff ที่ถูกทับ
- ใช้ [SHARED_MQTT_CONTRACT.md](../../SHARED_MQTT_CONTRACT.md) ที่ root ตรงกับไฟล์ผู้ใช้ทุก byte: SHA-256 `46b4db8e4c394990a92899f6b48381a134eaf5a1f03ff14ec77ed9fd0b437977`
- Header ของต้นฉบับยังระบุ proposed แต่ผู้ใช้ยืนยันใน conversation ว่า **“ทั้งสองทีมอนุมัติแล้ว ให้ implement ฉบับนี้”** จึงดำเนิน implementation หลังคำยืนยัน เก็บต้นฉบับเหมือนเดิม ไม่แก้ metadata แล้วสร้าง contract คนละฉบับ
- Revision บน full online status คือ `shared-v1`; `schema_version` ยังคง 1 ไม่มี revision field เพิ่มใน base telemetry/ACK/alert/LWT
- Gateway baseline ที่ตรวจ read-only ใน preflight: `e028756bcb9aae8892bb907439ffb8ff21136991` ไม่มีการแก้หรือรัน Gateway/Pi repository และไม่ได้ยืนยันว่า peer implementation ปัจจุบันเสร็จแล้ว
- ไม่มี commit, push, firmware upload, serial command, live actuator MQTT publish หรือการแก้ `secrets.h`/real credentials/broker IP งานนี้ใช้ GPIO/network mocks และ broker ส่วนตัวบน temporary loopback port เท่านั้น

## สิ่งที่เปลี่ยนและ source references

| File | Purpose / implementation |
| --- | --- |
| Root `SHARED_MQTT_CONTRACT.md` | Exact approved input; single protocol source of truth |
| [sensor_data.h](../include/sensor_data.h#L39) | `validWeight()` finite 0–10 kg; `validMotion()` shared sanity limits; `readingUsable()` รวม predicate/freshness |
| [sensors.h](../include/sensors.h#L94) | `readWeight()` ใช้ shared predicate ก่อนเข้า valid cache; `pollSensors()` ที่ line181 ทำ stale weight/raw cache invalid จนกว่าจะมี sample ใหม่ ไม่ resurrect หลัง uptime wrap |
| [alert_manager.h](../include/alert_manager.h#L235) | Weight reference/reading ใช้ predicate เดียวกัน; แก้ comment เก่าเท่านั้นในส่วนอื่น ไม่เปลี่ยน detector algorithms/thresholds |
| [config.h](../include/config.h#L22) | เพิ่ม revision และ timed-buzzer bounds; ค่าที่มีอยู่เดิมทุก define คงเดิม |
| [actuators.h](../include/actuators.h#L99) | `requestRemoteBeep()` จอง RemotePulse owner; `finishRemoteBeep()` line92 เก็บ actual stop/result; `updateActuators()` line186 ใช้ local timer; ลบ indefinite hold path |
| [locker_main.cpp](../src/locker_main.cpp#L89) | Serial s เรียก bounded unlock pulse; reporting ใช้ predicates และ loop line206 สังเกต state/health ก่อน synchronous network I/O |
| [mqtt_handler.h](../include/mqtt_handler.h#L64) | Canonical alert mapping; `serviceMQTTActuatorEvents()` line96 ส่ง lifecycle ตาม original ID/actual stage time; `mqttCallback()` line126 ตรวจ duration ก่อน output |
| [mqtt_handler.h status](../include/mqtt_handler.h#L171) | `mqttStateBits()`/`mqttStatus()`/`checkMQTTSensorHealth()` ใช้ validity เดียวกัน เพิ่ม orientation/revision และ publish เมื่อ state/validity เปลี่ยน; failed snapshot หยุด history flush |
| [secrets.example.h](../include/secrets.example.h), [acl.example](../tools/mqtt/acl.example) | Template user node01; dev ACL ใช้ gateway/node01 ตาม shared roles ไม่แก้ real password file หรือ Pi ACL |
| [mqtt_test.py](../scripts/mqtt_test.py#L114) | Shared schema/range validator; `StatusAnchor` line179 ใช้ full live revision/2 s/exact uptime; CLI line218 รอ7 s, terminal timeout6 s, opt-in/duration, ไม่ retry |
| [verify_nonblocking.py](../test/verify_nonblocking.py) | เปลี่ยน hold expectations เป็น bounded s/repeated/stop/cooldown regression |
| [verify_sensor_sampling.py](../test/verify_sensor_sampling.py) | Actual acquisition ต่อถึง main/telemetry/status/health; negative/zero/stale/range และ uptime wrap cache tests |
| [verify_mqtt.py](../test/verify_mqtt.py) | Duration types/bounds, ownership/preemption, ACK cancel/time, revision/state, replay/dedup, packet size และ golden checks |
| [verify_mqtt_tool.py](../test/verify_mqtt_tool.py) | Production validator/CLI กับ fake transport/clock; passive, initial retained/old revision/legacy/no status ไม่ publish; terminal-only/missing/session-change cases |
| [verify_broker.py](../test/verify_broker.py) | Isolated actual broker: all seven topic permissions, wrong password/anonymous/cross-role denied, retain/LWT/restart |
| [shared_v1_payloads.json](../test/fixtures/shared_v1_payloads.json) | 38 synthetic production serializer fixtures สำหรับส่งต่อ Gateway owner |
| [README](../README.md), [MQTT_CONTRACT.md](MQTT_CONTRACT.md), [TESTING.md](TESTING.md) | Current behavior/deployment; local contract เปลี่ยนเป็น pointer ไป shared file ไม่รักษา competing schema |
| `docs/MQTT_ALIGNMENT_REPORT.md` | รายงานนี้ |

`platformio.ini`, Wi-Fi scheduler, standalone source programs, GPIO, calibration, existing configuration values และ source filters เทียบกับ baseline แล้วตรงเดิม Offline ELF ตรวจด้วย nm แล้วไม่พบ `mqttClient`, `mqttLoop`, `connectWiFi` ยังไม่มี network runtime ใน offline build

## พฤติกรรมที่ได้

- **Validity:** invalid sample ไม่เข้า valid fresh cache และไม่ publish เป็นศูนย์ ทั้ง reporting/status/health ใช้ predicate เดียวกัน ค่าศูนย์ที่เป็น valid measurement จริงยังส่งได้; 5–10 kg ไม่ถูกตัดด้วย business max5 kg ของ Gateway ไม่เพิ่ม deadband/auto-tare/filter หรือ reject ค่าที่ซ้ำ
- **HX711 finding:** raw0 คำนวณด้วย calibration เดิมได้ประมาณ −1.53106317 kg ตรงกับ externally reported −1.5310632 kg; plain INPUT DOUT และ ready=LOW อาจให้ผลนี้เมื่อ input ลอย/ค้าง LOW เป็น inference ไม่ใช่ electrical diagnosis Predicate ใหม่ suppress กรณีนี้ แต่ค่าบังเอิญอยู่ในช่วงยังไม่พิสูจน์ connectivity ไม่เปลี่ยน bias/pull-up โดยไม่ตรวจ hardware
- **Status:** full retained snapshot มี revision/orientation flag และเปลี่ยนเมื่อ health/alert/tamper state เปลี่ยน โดยไม่อิง sample sequence ทุกครั้ง Initial health event grace3 s ยังคงอยู่ แต่ validity flags ไม่รอ grace ก่อนถูกต้อง
- **Commands:** คง current session, boot, TTL1–10000 ms, 32-ID dedup และ capacity rejection; เพิ่ม duration100–1000 ms เฉพาะ buzzer ON มี type/bound/incompatible-state checks และปฏิเสธ embedded NUL suffix ใน critical strings ไม่มี legacy fallback
- **Timed beep:** accepted/queued → started/buzzer_active → completed/beep_finished หลัง timer; early stop/preemption ให้ cancelled/stopped_before_deadline พร้อม original ID และ captured timestamp ไม่มี premature completed และ repeated command ไม่ต่อเวลา
- **Ownership:** timed beep ไม่แย่ง owner อื่นหรือ tamper incident ที่ยัง active รวมกรณี mute แล้ว; new local tamper สามารถยกเลิก RemotePulse แล้วส่งเสียง alarm ได้ Serial b/explicit continuous ON/OFF ใช้ manual semantics เดิม และ x/OFF ไม่ re-sound incident เดิม
- **Solenoid:** Serial s และ MQTT unlock เป็น pulse500 ms/cooldown5000 ms ไม่มี hold API/flag เหลือ; relay HIGH active/LOW idle และ safe init เดิม x หยุดเมื่อประมวลผล ไม่มี automatic solenoid action
- **Events:** sustained_shake/orientation_change → tamper_detected/high, high_temperature → temperature_high/high, weight_change → weight_anomaly/medium, sensor_failure → sensor_error/medium พร้อม source_event/state/identity/context อื่นตาม shared table Unused acceleration/rotation enum ไม่ถูกเปิดเป็น detector ใหม่
- **Outbox:** คง RAM16 shared entries/drop-oldest/no persistence; current snapshot ต้องผ่าน publish ก่อน flush history หนึ่งรายการต่อ loop แต่ QoS0 true ยังไม่ใช่ broker receipt ไม่มี lossless/exactly-once guarantee

## Commands executed และผล

```sh
python3 test/verify_nonblocking.py
python3 test/verify_sensor_sampling.py
python3 test/verify_alerts.py
python3 test/verify_mqtt.py --update-fixtures
python3 test/verify_mqtt.py
python3 test/verify_mqtt_tool.py
python3 test/verify_broker.py
/Users/tahphalat/.platformio/penv/bin/pio run -e board_test -e hx711_test -e mpu6050_test -e ky001_test -e buzzer_test -e solenoid_test -e offline_locker_full -e locker_full > /private/tmp/shared-mqtt-build-all.log 2>&1
```

| Suite | Final result / evidence |
| --- | --- |
| nonblocking | PASS: offline + online, 2 native binaries |
| sensor_sampling | PASS: acquisition + actual pipeline through telemetry/status/health, 2 native binaries |
| alerts | PASS: default, armed-weight, online without network, optional tilt, 4 native binaries; existing detector regressions retained |
| mqtt | PASS: full shared-v1 cases + enabled orientation status, 2 native binaries; 38 golden fixtures match production output and shared validator |
| mqtt_tool | PASS: Python schema/boundary assertions, CLI argument guards, fake transport/clock scenarios; no socket opened |
| broker | PASS: Mosquitto2.1.2, gateway/node01 roles and anonymous/bad-password denial, pub/sub, retained/LWT, restart/reconnect; temporary process terminated |
| Preservation / static checks | PASS: existing config values, board/env/source filters, standalone programs, Wi-Fi code; exact root contract SHA; offline binary symbol check |
| Hardware / Pi / real Gateway process | NOT RUN |

รวม 6 test scripts ผ่าน, 10 native test binaries ผ่าน และ 8 firmware environments build ผ่าน Native harness ใช้ mocked GPIO/bus/network/clock และ reporting interval100 ms เพื่อ stress; production reporting1000 ms ไม่เปลี่ยน ไม่ใช่ physical timing test

ระหว่างพัฒนาแก้ test harness compile-name collision และแยก pending direct-stop test ออกจาก Serial x test: Serial handler service actuator ก่อน parse ครบหนึ่งบรรทัด จึงอาจมี started แล้ว cancelled แทนการไม่เคยเริ่ม Expectation ใหม่ยังตรวจ output หยุดเมื่อ processed ไม่ได้ลบ assertion เพื่อซ่อน failure ผลรอบสุดท้ายไม่มี FAIL

| Environment | Build | Static RAM bytes | Flash bytes |
| --- | --- | ---: | ---: |
| board_test | SUCCESS | 21464 | 268913 |
| hx711_test | SUCCESS | 21480 | 270421 |
| mpu6050_test | SUCCESS | 21896 | 296637 |
| ky001_test | SUCCESS | 21512 | 273873 |
| buzzer_test | SUCCESS | 21768 | 273853 |
| solenoid_test | SUCCESS | 21464 | 269393 |
| offline_locker_full | SUCCESS | 22676 | 319745 |
| locker_full | SUCCESS | 61300 | 818261 |

Memory นี้เป็น PlatformIO static/image accounting ไม่ใช่ worst-case runtime heap/stack No upload ถูกเรียก

## Compatibility / acceptance C01–C14

PASS ใน node column หมายถึง scope ที่ระบุเท่านั้น ไม่ได้ประกาศทั้ง shared criterion ว่า integration ผ่านแล้ว

| ID | Node / local evidence | Remaining acceptance |
| --- | --- | --- |
| C01 | PASS — real isolated broker auth/ACL, six data topics + command, unauthorized/anonymous denied | Pi broker deployment และ actual node01 provisioning NOT RUN |
| C02 | PASS — production test client revision/full/retained gate, 2 s exact anchor, 7 s no-publish timeout | Real Gateway readiness/API implementation NOT RUN |
| C03 | PASS — native unlock500 ms/lock/ACK stages; no physical confirmation | Real GPIO/coil/door timing NOT RUN |
| C04 | PASS — invalid JSON/ID/action/state/duration, session/expiry/types, duration bounds, uint32 wrap | Hardware invalid/replay matrix NOT RUN |
| C05 | PASS — duplicate/capacity/busy/cooldown and non-extending timers | Gateway retransmission/outcome handling NOT RUN |
| C06 | PASS — original-ID staged/cancel ACK; tool terminal-only/missing/session-change handling | Gateway futures/correlation/legacy/out-of-order/late-ACK business policy NOT RUN |
| C07 | PASS — local timed beep/deadline, network-I/O gate, owner/tamper/stop/preemption, no early completion | Physical buzzer and actual admin API beep NOT RUN |
| C08 | PASS — native reconnect preserves boot/renews session/restores subscription/rejects old envelope; real broker LWT/restart | Real ESP32 power loss LWT, Pi liveness/stale15 s handling NOT RUN |
| C09 | PASS — mocked raw0/not-ready/negative/nonfinite/zero/over-range/stale cache consistency | Disconnected module/bridge, mounted known mass and measured near-zero noise NOT RUN |
| C10 | PASS — -55/125°C boundaries, high vibration, invalid flags, weight5.1 kg transport | Gateway live-cache/history invalidation/stability and real measurements NOT RUN |
| C11 | PASS — canonical source/severity, both transitions/IDs, current snapshot barrier, bounded/drop-count outbox | Gateway condition dedup/history reconciliation and real offline incidents NOT RUN |
| C12 | PASS — all node suites + isolated broker + all8 builds | Gateway tests and updated simulator integration NOT RUN |
| C13 | NOT RUN — no connected physical sensor/actuator acceptance in this task | Installed calibration, alerts offline, GPIO/power/coil/buzzer/door tests required |
| C14 | NOT RUN | Pi + updated Gateway + real ESP32 + business/API/UI E2E required; simulator stopped |

**Node-side P0 requirements covered by the automated checks pass. Overall system acceptance remains incomplete.**

## Remaining limitations และ deployment handoff

1. `secrets.h`, real SSID/password/IP ไม่ถูกเปลี่ยน ต้อง provision node01 privately ก่อน deployment ไม่ assume บัญชีจริงจาก template
2. Hardware acceptance เก่าเป็น user-supplied evidence ของ baseline: Wi-Fi/auth/publish/subscribe, invalid JSON/ID, buzzer on/off ACK, unlock/lock ACK, firmware-reported501 ms, reconnect sessionใหม่/bootเดิม ผ่านขณะถอด sensors/loads ไม่ได้ reproduce ในงานนี้และไม่พิสูจน์ physical output/new firmware
3. Calibration ยังใช้ estimated440 g reference: offset8823/factor5762.6623 counts/kg ไม่ auto-tare; negative noise ใกล้ศูนย์อาจทำให้ invalid/health flip ต้องวัดแล้วตกลง deadband แยก ห้ามถือ range predicate ว่าพิสูจน์ HX711/load-cell presence
4. ไม่มี hardware feedback/cutoff ที่ยืนยันในงานนี้ ยังมี HX711 internal wait หลัง readiness race, I²C timeout20 ms/transaction, OneWire/Serial, DNS/TCP connect/write และ MQTT timeout1 sต่อbyte ไม่ใช่ global deadline CPU/library hang ยังหน่วง local shutdown ได้ ต้องใช้ independent hardware cutoff/driver/coil rating ตามความเสี่ยง
5. DS18B20 ROM address/MPU init failure ไม่เพิ่ม automatic rediscovery/re-init ควร reboot หลังต่อกลับเพื่อยืนยัน configuration ใหม่ ไม่มี hotplug guarantee
6. Weight/orientation detectors ยังปิด default ไม่ auto-arm Weight explicit disarm รีเซ็ต latch ตามของเดิมโดยไม่ได้ emit clear ในเส้นทางนั้น; snapshot weight_alert=false เป็น current truth ต้องตกลง lifecycleเพิ่มเติมก่อนเปิดใช้ feature นี้จริง ไม่เปิดเพิ่มในงานนี้
7. PubSubClient callback แยก retain flagไม่ได้ current-session retained commandที่ยัง validอาจทำงานได้ ผู้ส่งต้องretain=false + version/freshness gate; clear retained commandเก่าโดยbroker operatorก่อนเปิดโหลด และหยุดsimulator
8. QoS0/outbox16/drop-oldest/rebootloss ยังมี ACK/event loss และ late history จึงห้าม retry uncertain unlock หรืออนุมาน physical state ไม่มี guarantee end-to-end delivery หรือ real-time shutdown
9. No approved design deviations. Extra defensive checks คือ stale-cache invalidation และ critical-string NUL rejection ตาม freshness/ASCII requirements; ไม่เปลี่ยน GPIO/calibration/detector thresholds/solenoid polarity หรือเปิด disabled features

Gateway owner ต้องใช้ shared file SHA เดียวกัน และทำ revision/fresh-status gate, exact uptime anchor/session/TTL, terminal ACK correlation แทน success/lock_state/legacy status, canonical active/clear dedup/history, sensor live-cache invalidation, bounded admin beep250 ms, simulator และ recovery policy ตาม contract ก่อนเปิด actuator flow ฝั่ง Pi

ขั้นตอน manual ทั้งหมดอยู่ [TESTING.md](TESTING.md): private authenticated broker → simulator off/loads disconnected → clear retained commands → local credential provisioning → build/upload locker_full เอง → passive monitor/revision → opt-in command/GPIO tests → sensors/calibration → physical loads → Pi E2E โดยให้ operator ตรวจ uncertain outcome ก่อนสั่งใหม่

## Production payload examples

ตัวอย่างด้านล่างคัดจาก golden production output ด้วย mocked input/clock ไม่ใช่ live session IDs หรือผล detector timing จริง ดูทุก telemetry/LWT/canonical active-clear/sensor-error/command/ACK stage ใน fixture file ข้างบน

weight — `locker/01/weight`

```json
{"device_id":"ESP32_LOCKER_01","weight_kg":0.123456702,"timestamp":0}
```

full online status — `locker/01/status`

```json
{"schema_version":1,"device_id":"ESP32_LOCKER_01","locker_id":"01","boot_id":"0000009e0000009f","timestamp":1000,"status":"online","command_session":"000000a2000000a3","contract_revision":"shared-v1","tamper_state":"NORMAL","temperature_alert":false,"weight_alert":false,"orientation_alert":false,"motion_valid":false,"weight_valid":false,"temperature_valid":false,"outbox_dropped":0,"publish_failures":0}
```

timed beep command — `locker/01/command`

```json
{"command_id":"beep-1","action":"buzzer","session":"000000ae000000af","issued_at_ms":0,"ttl_ms":5000,"state":"on","duration_ms":250}
```

timed beep completion — `locker/01/ack`

```json
{"schema_version":1,"device_id":"ESP32_LOCKER_01","locker_id":"01","boot_id":"000000ac000000ad","timestamp":250,"command_id":"beep-1","action":"buzzer","status":"completed","reason":"beep_finished","physical_confirmed":false}
```

canonical tamper active — `locker/01/alert`

```json
{"schema_version":1,"device_id":"ESP32_LOCKER_01","locker_id":"01","boot_id":"000000e8000000e9","timestamp":123,"event_id":3,"event":"tamper_detected","source_event":"sustained_shake","severity":"high","state":"active","value":3,"threshold":3,"unit":"abnormal_subwindows","accel_peak":2.8,"gyro_peak":1.7}
```

sensor error — `locker/01/alert`

```json
{"schema_version":1,"device_id":"ESP32_LOCKER_01","locker_id":"01","boot_id":"000000f8000000f9","timestamp":3000,"event_id":3,"event":"sensor_error","source_event":"sensor_failure","severity":"medium","reason":"invalid_or_stale","sensor":"mpu6050","state":"active"}
```

## Review snapshot

`git diff --stat` ด้านล่างนับเฉพาะ tracked changes; มี new/untracked อีก 3 files: root shared contract, report นี้ และ fixture JSON ไม่มีการ stage/commit

```text
 node/README.md                      |  12 ++-
 node/docs/MQTT_CONTRACT.md          | 171 ++++---------------------------
 node/docs/TESTING.md                | 156 +++++++++++-----------------
 node/include/actuators.h            |  53 +++++++---
 node/include/alert_manager.h        |   6 +-
 node/include/config.h               |   3 +
 node/include/mqtt_handler.h         | 109 +++++++++++++++-----
 node/include/secrets.example.h      |   2 +-
 node/include/sensor_data.h          |  18 +++-
 node/include/sensors.h              |   6 +-
 node/scripts/mqtt_test.py           | 199 ++++++++++++++++++++++++++++++++----
 node/src/locker_main.cpp            |  14 +--
 node/test/verify_broker.py          |  31 ++++--
 node/test/verify_mqtt.py            | 123 ++++++++++++++++++++--
 node/test/verify_mqtt_tool.py       | 153 +++++++++++++++++++++++----
 node/test/verify_nonblocking.py     |  18 ++--
 node/test/verify_sensor_sampling.py |  59 ++++++++++-
 node/tools/mqtt/acl.example         |  13 ++-
 18 files changed, 771 insertions(+), 375 deletions(-)
```

`git status --short` จาก node/:

```text
 M README.md
 M docs/MQTT_CONTRACT.md
 M docs/TESTING.md
 M include/actuators.h
 M include/alert_manager.h
 M include/config.h
 M include/mqtt_handler.h
 M include/secrets.example.h
 M include/sensor_data.h
 M include/sensors.h
 M scripts/mqtt_test.py
 M src/locker_main.cpp
 M test/verify_broker.py
 M test/verify_mqtt.py
 M test/verify_mqtt_tool.py
 M test/verify_nonblocking.py
 M test/verify_sensor_sampling.py
 M tools/mqtt/acl.example
?? ../SHARED_MQTT_CONTRACT.md
?? docs/MQTT_ALIGNMENT_REPORT.md
?? test/fixtures/
```
