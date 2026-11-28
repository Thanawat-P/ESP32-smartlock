# ทดสอบและ deploy shared-v1

Protocol อยู่ที่ [Shared MQTT Contract](../../SHARED_MQTT_CONTRACT.md) เพียงฉบับเดียว ใช้ GPIO/PlatformIO commands ตาม [README](../README.md) และดูผลรอบนี้ใน [alignment report](MQTT_ALIGNMENT_REPORT.md) คำสั่ง upload/actuator ด้านล่างให้ผู้ใช้รันเอง ไม่มีการทดสอบฮาร์ดแวร์อัตโนมัติ

## 1. Automated checks

ต้องมี Python 3, clang++ และ PlatformIO (`pio` หรือ `~/.platformio/penv/bin/pio`) Build ก่อนให้ host tests พบ ArduinoJson:

```sh
pio run -e board_test -e hx711_test -e mpu6050_test -e ky001_test -e buzzer_test -e solenoid_test -e offline_locker_full -e locker_full
python3 test/verify_nonblocking.py
python3 test/verify_sensor_sampling.py
python3 test/verify_alerts.py
python3 test/verify_mqtt.py
python3 test/verify_mqtt_tool.py
python3 test/verify_broker.py
```

| Test | ขอบเขต |
| --- | --- |
| nonblocking | Production main/actuators กับ mocked clock/GPIO/network: pulse, stop, cooldown, rollover, sampling |
| sensor_sampling | Production acquisition ต่อถึง telemetry/status/health: invalid/negative/zero/over-range/stale, ranges, SI units, async DS18B20 |
| alerts | Detector เดิม: baseline, impact/shake, coverage/recovery, temperature hysteresis, armed weight, optional tilt, sound priority |
| mqtt | Production serializers/parser: canonical schema, revision, ACK, timed beep/owner/cancel, session/dedup/TTL, outbox/packet bounds; เทียบ golden JSON |
| mqtt_tool | Production validator และ CLI กับ fake transport: passive default, opt-in, revision/retain gate, 2 s anchor, 7 s wait, 6 s terminal timeout |
| broker | Mosquitto จริงบน temporary loopback port: auth/ACL node01/gateway, pub/sub, retain/LWT/restart; ไม่เชื่อม ESP32 |

[Golden payloads](../test/fixtures/shared_v1_payloads.json) เป็น synthetic output ของ production C++ ไม่ใช้ live credentials/session IDs ถ้าตั้งใจเปลี่ยน serializer ให้ตรวจ contract ก่อน regenerate ด้วย `python3 test/verify_mqtt.py --update-fixtures`; default test เปรียบเทียบไฟล์เดิม ไม่เขียนทับ

## 2. Broker บน Mac แบบ isolated

ตรวจ `command -v mosquitto mosquitto_pub mosquitto_sub mosquitto_passwd` ถ้ายังไม่มีใช้ `brew install mosquitto` (ผู้ใช้ติดตั้งเอง) Apple Silicon อาจต้องเพิ่ม `/opt/homebrew/bin:/opt/homebrew/sbin` เข้า PATH ไม่ต้องเปิด system service

```sh
python3 tools/mqtt/start_broker.py --port 18884
python3 scripts/mqtt_test.py --broker 127.0.0.1 --port 18884 --self-test
python3 tools/mqtt/start_broker.py --stop
```

Health check ใช้ `gateway/01/test/<random>/...` ตรวจ pub/sub/retain/LWT แล้วล้าง test retained messages ไม่ส่ง locker commands Default listener anonymous เฉพาะ loopback; ESP32 เข้าไม่ได้ Config/log/PID อยู่ `.local/mqtt/` ที่ Git ignore Script หยุดเฉพาะ broker ที่เปิดด้วย config นี้ หาก startup ล้มเหลวดู log/port conflict ไม่ kill service อื่น

## 3. Manual LAN deployment

เริ่มโดย **ถอด actuator loads และหยุด simulator** ใช้หนึ่ง node เท่านั้น Broker ต้องตั้ง auth/ACL ตาม contract; [acl.example](../tools/mqtt/acl.example) ใช้ node01/gateway ตรงกับ Pi แยก credentials ของสองบัญชี ใช้ trusted LAN ไม่มี public port forwarding

Mac test broker: ตรวจ interface ด้วย `route -n get default`; ตัวอย่างใช้ en0 ให้เปลี่ยนตามจริง ทั้งสองอุปกรณ์ต้องอยู่ LAN เดียวกัน ESP32 ใช้ Wi-Fi 2.4 GHz ตรวจ firewall และ guest/AP isolation ตามจำเป็น:

```sh
export LOCKER_BROKER_IP="$(ipconfig getifaddr en0)"
mkdir -p .local/mqtt
chmod 700 .local/mqtt
if [ -f .local/mqtt/passwords ]; then
  mosquitto_passwd .local/mqtt/passwords node01
else
  mosquitto_passwd -c .local/mqtt/passwords node01
fi
mosquitto_passwd .local/mqtt/passwords gateway
chmod 600 .local/mqtt/passwords
python3 tools/mqtt/start_broker.py --bind "$LOCKER_BROKER_IP" --port 1883 --password-file .local/mqtt/passwords --acl-file tools/mqtt/acl.example
export MQTT_TEST_USERNAME=gateway
read -s 'MQTT_TEST_PASSWORD?MQTT password: '
export MQTT_TEST_PASSWORD
python3 scripts/mqtt_test.py --broker "$LOCKER_BROKER_IP" --port 1883 --self-test
```

ใช้ `-c` เฉพาะสร้าง password file ครั้งแรกเพื่อไม่ทับ users เดิม ใน terminal ใหม่ต้องตั้ง IP/auth อีกครั้ง ถ้า port 1883 ถูกใช้ เปลี่ยนทุก client ให้ตรงกัน MQTT ยังไม่เข้ารหัส

ก่อนเปิดโหลดให้ broker operator ล้าง retained command เก่าและตรวจว่าไม่มี publisher/simulator ส่งกลับมาใหม่ ตัวอย่างใช้ env ข้างบน ส่งเฉพาะ payload ว่าง:

```sh
python3 - <<'PY'
import os,sys
sys.path.insert(0,'scripts')
from mqtt_test import Client
c=Client(os.environ['LOCKER_BROKER_IP'],1883,os.environ['MQTT_TEST_USERNAME'],os.environ['MQTT_TEST_PASSWORD'])
c.publish('locker/01/command','',retain=True)
c.close()
PY
```

Empty command อาจได้ invalid_json ตามปกติ ห้ามทดสอบด้วย retained unlock เพราะ PubSubClient callback แยก retain flag ไม่ได้

ตั้ง ignored `include/secrets.h` ในเครื่องเอง: `WIFI_SSID/WIFI_PASSWORD`, `MQTT_BROKER` เป็น Pi/Mac LAN IP ที่เข้าถึงได้ (ไม่ใช่ localhost), `MQTT_PORT=1883`, `MQTT_USERNAME="node01"`, `MQTT_PASSWORD` ให้ตรง broker หากยังไม่มีจึงคัดลอก [template](../include/secrets.example.h) ห้ามทับไฟล์เดิมหรือ commit credentials/binary ที่ฝัง credentials

ปิด Serial Monitor ก่อน upload และระบุ environment ชัดเจน:

```sh
git check-ignore include/secrets.h include/secret.h .local/mqtt/passwords
pio device list
pio run -e locker_full -t upload
pio device monitor -e locker_full -b 115200
```

คาดว่า System Ready → Wi-Fi IP → MQTT connected โดยไม่มี solenoid pulse เอง ใช้ terminal ที่ตั้ง IP/auth ไว้อ่านข้อมูลสดและตรวจ invalid commands:

```sh
python3 scripts/mqtt_test.py --broker "$LOCKER_BROKER_IP" --port 1883 --duration 30
python3 scripts/mqtt_test.py --broker "$LOCKER_BROKER_IP" --port 1883 --invalid-tests --duration 30
```

Monitor ตรวจ JSON/ranges/revision แต่ไม่ได้รับรอง sensor connectivity การสั่งงานต้องรอ full live shared-v1 status ใหม่ภายใน 7 s ใช้ timestamp เดิมจาก status อายุ ≤2 s เป็น anchor ไม่ extrapolate/ใช้ Unix time ถ้าส่งแล้วไม่มี terminal ภายใน 6 s หรือ boot/session เปลี่ยน ให้ถือ outcome uncertain และไม่ retry อัตโนมัติ

## 4. Actuator tests แบบ opt-in — ยังไม่ได้รัน

เริ่มวัด GPIO26/27 โดยไม่มีโหลด หลังยืนยัน driver/polarity/power จึงต่ออุปกรณ์จริง เครื่องมือไม่สั่ง actuator ถ้าไม่ใส่ `--allow-actuators`:

```sh
python3 scripts/mqtt_test.py --broker "$LOCKER_BROKER_IP" --port 1883 --action buzzer --state on --duration-ms 250 --allow-actuators --duration 15
python3 scripts/mqtt_test.py --broker "$LOCKER_BROKER_IP" --port 1883 --action unlock --allow-actuators --duration 15
python3 scripts/mqtt_test.py --broker "$LOCKER_BROKER_IP" --port 1883 --action lock --allow-actuators --duration 15
python3 scripts/mqtt_test.py --broker "$LOCKER_BROKER_IP" --port 1883 --action buzzer --state off --allow-actuators --duration 15
```

Timed beep ต้องจบด้วย local timer ไม่อาศัย network OFF และต้องได้ completed หลังหมดเวลา; ถ้ามี tamper/owner อื่นให้ rejected `buzzer_busy` ไม่มีการแย่งเสียง คำสั่ง buzzer ON ที่ **ไม่ส่ง duration** ยังเป็น continuous ตาม explicit legacy semantics ไม่ใช่ admin beep

Serial `b/s/x/h` ใช้ตาม README: **s เป็น bounded 500 ms pulse แล้ว** MQTT lock อาจรอจน pulse จบเพราะพัก network I/O จึงไม่ใช่ emergency stop ทุก ACK `physical_confirmed:false` Arrival time ของ ACK ไม่ใช่ GPIO transition

## 5. Hardware และ Pi acceptance — NOT RUN สำหรับ shared-v1

เทียบ C01–C14 ใน shared contract เก็บ Serial/MQTT, uptime, max sampling gap และ GPIO traces แยกจากผล mock/native:

| กรณี | สิ่งที่ต้องตรวจจริง |
| --- | --- |
| Sensor validity/calibration | HX711 module ถอดออก และ load cell ถอดจาก HX711 แยกกรณี; ค่านอกช่วงไม่ publish/ไม่ fake zero; ว่าง/มวลที่ชั่งจริงหลายจุด/reboot ขณะมีของไม่ tare |
| Near zero / stable load | ค่าติดลบเล็กน้อยถูก suppress ตาม contract; วัด noise ก่อนเสนอ deadband ห้ามเดาค่า/ตัดสินว่า readings ซ้ำคือ fault |
| DS18B20 / MPU | ติดตั้ง/ช่วงค่าจริง, high temperature/vibration, invalid/stale flags; startup init ไม่ผ่านอาจต้อง reboot หลังต่อกลับ ไม่มี automatic re-init/rescan ใหม่ |
| Local alerts offline | Baseline/coverage, impact สั้นไม่ active, sustained translation/rotation/ผสม active ครั้งเดียว; recovery/clear และ mute ตาม README ไม่มี automatic unlock |
| Pulse / beep / reset | วัด deadline/cooldown ด้วย GPIO/โหลดจริง, x stop, ไม่มี indefinite s hold, reset idle; timed beepหมดเองเมื่อ network หาย; manual/tamper priority |
| Network/replay | Broker restart: boot เดิม/session ใหม่ ไม่มี auto-actuation; power lossขณะ broker อยู่: retained LWT; stale/duplicate/expired/old-session rejection; ไม่ทดสอบ retained unlock กับโหลดจริง |
| Offline history | ทำ active แล้ว clear ขณะ broker หยุด; reconnect มี current status ก่อน history, overflow 16 messages นับ drops; gateway ไม่ให้ history ทับ current state |
| Pi end-to-end | Simulator หยุด, revision ผ่าน gate, deposit/retrieval/adminbeep, uncertain command เข้าระบบ recovery, validity/history/alertsและUIสอดคล้องกับGateway รุ่นใหม่ |

HX711 library ใช้ DOUT เป็น INPUT และ ready คือ LOW จึงอาจอ่านขาลอยเป็น raw 0 (=ประมาณ −1.5310632 kg หลัง calibration) Predicateใหม่กันกรณีนี้ แต่ค่าที่บังเอิญอยู่ในช่วงยังไม่พิสูจน์การต่อจริง ยังไม่เปลี่ยน bias/pull-up: ต้องตรวจวงจรและโมดูลก่อน เพราะ module ขาดกับ bridge ขาดต่างกัน ไม่มี blanket stuck-value rejection

ห้าม short/live-unplug buses เพื่อทำ fault injection ใช้ fixture ที่เหมาะสมหรือปิดไฟก่อนเปลี่ยนสาย ยังมี HX711 internal wait, synchronous I²C/OneWire/Serial/DNS/TCP และ MQTT timeout ต่อ byte; software timer ไม่ใช่ hard real-time ต้องมี hardware cutoff/driver ที่เหมาะสมหากต้องจำกัดพลังงานแม้ CPU ค้าง

Pi migration ให้ผู้ดูแลติดตั้ง `sudo apt install mosquitto mosquitto-clients`, สร้าง private credentials/ACL ตาม contract และตรวจ listener/firewall เอง สร้าง password file ใหม่เมื่อ hash จาก Mac ไม่เข้ากับ Mosquitto รุ่นเก่า เปลี่ยนเฉพาะ local node broker host/port/auth แล้ว build/upload เอง ไม่แก้ GPIO/calibration หรือใช้ anonymous listener เพื่อข้าม auth Gateway owner ต้องส่งรุ่นที่รองรับ revision/envelope/ACK/canonical alerts และ updated simulator ก่อนทำ C14
