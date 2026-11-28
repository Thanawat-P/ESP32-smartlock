# คู่มือทดสอบ Smart Locker

รันจาก `smart-locker/node/` ใช้ `pio` และการต่อสายตาม [README](../README.md); MQTT schemas อยู่ [contract](MQTT_CONTRACT.md) คำสั่ง upload/actuator ด้านล่างให้ผู้ใช้รันเอง

## 1. Automated checks

ต้องมี Python 3, clang++ และ PlatformIO Build ก่อนเพื่อให้ host tests พบ ArduinoJson:

```sh
pio run -e board_test -e hx711_test -e mpu6050_test -e ky001_test -e buzzer_test -e solenoid_test -e offline_locker_full -e locker_full
python3 test/verify_nonblocking.py
python3 test/verify_sensor_sampling.py
python3 test/verify_alerts.py
python3 test/verify_mqtt.py
python3 test/verify_mqtt_tool.py
python3 test/verify_broker.py
```

| Test | ตรวจอะไร / อุปกรณ์ที่ใช้ |
| --- | --- |
| `verify_nonblocking.py` | Production actuator/main + mocked clock/GPIO/network: timing, stop, hold, cooldown, rollover, sensor sampling |
| `verify_sensor_sampling.py` | Production acquisition + mocked buses: readiness, SI units, I²C fault, async temperature |
| `verify_alerts.py` | Production detection: stationary/impact/shake/window coverage/recovery/invalid data, temperature hysteresis, armed weight, optional tilt, buzzer priority และไม่ auto-unlock |
| `verify_mqtt.py` | Production MQTT + mocks: serialization, typed command, expiry/session/dedup, ACK, reconnect, outbox/failure/health |
| `verify_mqtt_tool.py` | Test-tool validation และ actuator opt-in guard; ไม่เปิด socket |
| `verify_broker.py` | Mosquitto จริงบน temporary loopback port: auth/ACL, pub/sub, retain, LWT, restart; ไม่เชื่อม ESP32 |

ผลล่าสุด **2026-11-28**: build ทั้ง 8 environments และ tests ทั้งหมดข้างต้นผ่านบนเครื่องพัฒนา รวม broker Mosquitto 2.1.2 แต่ **ESP32/Pi/end-to-end สำหรับ Phase 3 ยังไม่ได้ทดสอบ** Mock tests ไม่รับรอง physical timing/detection accuracy และ broker tests ไม่ยืนยัน firmware-to-broker delivery

## 2. Broker health check บน Mac

ตรวจ dependency ด้วย `command -v mosquitto mosquitto_pub mosquitto_sub mosquitto_passwd` หากยังไม่ติดตั้งใช้ `brew install mosquitto`; Apple Silicon อาจต้องเพิ่ม `/opt/homebrew/bin:/opt/homebrew/sbin` เข้า PATH ไม่ต้องเปิด system service

```sh
python3 tools/mqtt/start_broker.py --port 18884
python3 scripts/mqtt_test.py --broker 127.0.0.1 --port 18884 --self-test
```

ควรได้ BROKER PASS ใช้เฉพาะ `locker/01/test/<random>/...` และล้าง retained test messages ไม่สั่ง actuator Listener นี้ anonymous เฉพาะ loopback; ESP32 เข้าไม่ได้ หากต้องการลอง CLI ให้เปิด subscriber อีก terminal แล้ว publish:

```sh
mosquitto_sub -h 127.0.0.1 -p 18884 -t 'locker/01/#' -v
mosquitto_pub -h 127.0.0.1 -p 18884 -t locker/01/test/manual -m '{"ok":true}'
```

ก่อนเปิด LAN broker ให้หยุด instance นี้:

```sh
python3 tools/mqtt/start_broker.py --stop
```

Script ใช้ `.local/mqtt/` ที่ Git ignore, ตรวจ PID/config ก่อนหยุด และไม่แก้ system services หาก startup ไม่ผ่านดู `broker.log`/port conflict อย่า kill broker อื่น

## 3. เชื่อม ESP32 ผ่าน LAN

ใช้ trusted LAN เดียวกันและ Wi-Fi 2.4 GHz ตรวจ interface ด้วย `route -n get default`; ตัวอย่างใช้ `en0` ถ้าต่างให้เปลี่ยน อนุญาต incoming Mosquitto ใน macOS firewall ตามจำเป็น ตรวจ guest/AP isolation; ไม่ปิด firewall ทั้งเครื่องหรือ forward port ออก Internet

ตั้ง IP และ password file แบบ interactive โดยไม่ทับรายชื่อ users เดิม:

```sh
export LOCKER_BROKER_IP="$(ipconfig getifaddr en0)"
mkdir -p .local/mqtt
chmod 700 .local/mqtt
if [ -f .local/mqtt/passwords ]; then
  mosquitto_passwd .local/mqtt/passwords locker01
else
  mosquitto_passwd -c .local/mqtt/passwords locker01
fi
mosquitto_passwd .local/mqtt/passwords test_gateway
chmod 600 .local/mqtt/passwords
python3 tools/mqtt/start_broker.py --bind "$LOCKER_BROKER_IP" --port 1883 --password-file .local/mqtt/passwords --acl-file tools/mqtt/acl.example
```

`locker01` อ่าน command/เขียน telemetry; `test_gateway` อ่าน topics ของตู้/เขียน command/test ตาม [ACL](../tools/mqtt/acl.example) ถ้า port 1883 ถูกใช้ เปลี่ยนทุก client/firmware ให้ตรงกัน Script บังคับ password เมื่อเปิด LAN; traffic ยังไม่มี TLS

ตั้ง test-tool auth ใน zsh terminal ที่จะใช้ (รหัสผ่านไม่อยู่ใน CLI/history):

```sh
export MQTT_TEST_USERNAME=test_gateway
read -s 'MQTT_TEST_PASSWORD?MQTT password: '
export MQTT_TEST_PASSWORD
python3 scripts/mqtt_test.py --broker "$LOCKER_BROKER_IP" --port 1883 --self-test
```

หากเปิด terminal ใหม่ต้องตั้ง IP/auth อีกครั้ง คัดลอก [secrets.example.h](../include/secrets.example.h) เป็น `include/secrets.h` **เฉพาะเมื่อยังไม่มี** แล้วตั้ง `WIFI_SSID/WIFI_PASSWORD`, `MQTT_BROKER` เป็น LAN IP ที่หาได้, `MQTT_PORT=1883`, username `locker01` และรหัสผ่านตรง broker ห้ามใช้ localhost ของ ESP32 หรือ commit credentials/firmware ที่ฝัง credentials

```sh
git check-ignore include/secrets.h include/secret.h .local/mqtt/passwords
pio run -e locker_full -t upload
pio device monitor -e locker_full -b 115200
```

ปิด monitor ก่อน upload; ต้องใส่ `-e locker_full` เพราะ default เป็น offline คาดว่า Serial แสดง System Ready → WiFi connected/IP → MQTT connected โดยไม่ unlock เอง ใช้อีก terminal ตรวจข้อมูลสด:

```sh
python3 scripts/mqtt_test.py --broker "$LOCKER_BROKER_IP" --port 1883 --duration 30
python3 scripts/mqtt_test.py --broker "$LOCKER_BROKER_IP" --port 1883 --invalid-tests --duration 30
```

Monitor ตรวจ JSON/required field types และแสดง INVALID แต่ไม่ได้รับรองค่าจาก sensor ตัว invalid tests ส่งเฉพาะ malformed/unknown commands ควรได้ rejected และไม่สั่ง GPIO27

## 4. สั่ง actuator แบบ opt-in

คำสั่งต่อไปนี้ **สั่งฮาร์ดแวร์จริง** เริ่มตรวจ GPIO โดยถอดโหลด solenoid ก่อน เมื่อ power/driver/polarity ถูกต้องจึงต่อโหลดและเตรียมวิธีตัดไฟเอง Tool รอ fresh non-retained status แล้วสร้าง ID/session/TTL และส่ง `retain=false`:

```sh
python3 scripts/mqtt_test.py --broker "$LOCKER_BROKER_IP" --port 1883 --action unlock --allow-actuators --duration 15
python3 scripts/mqtt_test.py --broker "$LOCKER_BROKER_IP" --port 1883 --action lock --allow-actuators --duration 15
python3 scripts/mqtt_test.py --broker "$LOCKER_BROKER_IP" --port 1883 --action buzzer --state on --allow-actuators --duration 15
python3 scripts/mqtt_test.py --broker "$LOCKER_BROKER_IP" --port 1883 --action buzzer --state off --allow-actuators --duration 15
```

Unlock ควรมี accepted → started → completed; lock/buzzer accepted → completed ทุก ACK `physical_confirmed=false` วัด GPIO27 ด้วย logic analyzer เพื่อตรวจ pulse/cooldown ไม่ใช้ arrival time ของ ACK แทน GPIO และอย่า retry unlock อัตโนมัติเพราะ ACK หาย

ล้าง retained command เก่าด้วย payload ว่างโดยใช้ auth env เดิม:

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

Empty payload อาจได้ rejected invalid_json ตามปกติ ห้ามใช้ retained unlock ทดสอบบนตู้จริง เพราะ callback แยก retain flag ไม่ได้ รายละเอียด replay/delivery limitations อยู่ใน contract

## 5. Hardware acceptance checklist

ทดสอบ offline ก่อนตามคำสั่งใน README แล้วตรวจ online ซ้ำ บันทึก Serial/MQTT, uptime, max sampling gap และ GPIO26/27 traces **รายการนี้ยังไม่ได้ยืนยันบนฮาร์ดแวร์สำหรับ Phase 3**

| กรณี | วิธีตรวจ / ผลที่คาด |
| --- | --- |
| Stationary | ยึด MPU ให้แน่น วางนิ่งจน baseline ready แล้วรอ coverage ครบ window; ไม่เกิด false alert/unlock |
| Impact/brief movement | ขยับเบา ๆ ครั้งเดียว <500 ms แล้วรอ ≥3 s; ไม่เริ่ม sustained shake ห้ามกระแทก load cell/วงจร |
| Sustained shake | ขยับไปกลับ 2–3 s แบบเน้น translation, rotation แล้วผสม; ตรวจค่าจริงเกินเกณฑ์ใน README และ coverage 4/4 ก่อนคาดหวัง active |
| Incident/recovery | เขย่าต่อ >10 s ได้ active ครั้งเดียว; หยุดสั้นแล้วขยับไม่ clear; หยุดผ่าน recovery แล้วได้ clear ครั้งเดียว รอ 3 s แล้วเริ่มเหตุใหม่ |
| Buzzer/stop | ดังตลอด ACTIVE/RECOVERY; x mute แล้วไม่ดังซ้ำในเหตุเดิม; ตรวจ manual priority และ cooldown ของ alert อื่น ไม่มี GPIO27 active อัตโนมัติ |
| Actuator/reset | Serial b/s/x/h ตาม README; hold จน x และไม่กลับมาเปิดหลัง reset; คำสั่ง MQTT ซ้ำไม่ต่อ pulse/ข้าม cooldown |
| HX711 | ว่างใกล้ศูนย์, ขวดอ้างอิงใกล้ 0.440 kg, เอาออกกลับใกล้ศูนย์; reboot ขณะมีขวดแล้วไม่ tare หาย ตรวจหลายมวลที่ชั่งจริงก่อนรับรองความแม่นยำ |
| Temperature/weight | ตรวจ confirm/hysteresis ตาม README ด้วยการให้ความร้อนที่ปลอดภัย; weight ปิดและ disarm โดย default ไม่ auto-arm หลัง lock |
| Sensor failure | ปิดไฟก่อนถอด sensor แล้ว boot; ไม่เกิด alert จากข้อมูล invalid หรือส่งแทนด้วยศูนย์ หลัง grace มี sensor_failure; ต่อกลับอาจต้อง reset ไม่รับรอง hotplug |
| Wi-Fi/broker unavailable | Boot โดยไม่มี network แล้วตัดระหว่างใช้งาน; local processing ยังเดินตามข้อจำกัด library, retry ไม่ถี่; broker restart แล้วได้ subscription/session ใหม่ ไม่มี auto-unlock |
| Command safety | ใช้ fixture ไม่มีโหลดตรวจ malformed, wrong session, expired, duplicate และ cooldown; ต้องไม่เริ่ม/ต่อ pulse และไม่สร้าง ID ใหม่เพื่อหลบ dedup |
| Network loss ระหว่าง pulse | ตัด broker/network ขณะ active; ตรวจ pulse ตัดตาม loop และไม่เข้า network I/O ก่อนปิด; ACK อาจล่าช้าหรือหาย Serial x ไม่ใช่ hardware emergency stop |
| Offline event history | หยุด broker ทำ incident ให้ active แล้ว clear; เปิด broker: status NORMAL มาก่อน history active/clear; queue overflow อาจเสีย history และนับ drops |
| Power/USB | ตรวจ relay idle ระหว่าง reset, flyback/power/idle bias และไม่มี USB disconnect จากไฟตก |

ห้าม short/live-unplug buses เพื่อจำลอง fault ใช้ fixture ที่เหมาะสมหรือ startup disconnect สำหรับ recovery ที่ข้อมูลขาดต้องไม่ถือเป็น normal และต้อง rebuild coverage ดู `Motion Data/Window/Coverage/State` และ max gap; เปิด diagnostics ใน config ชั่วคราวแล้วคืนค่าเดิม การพิมพ์เองเพิ่ม latency ได้

## 6. ย้าย broker ไป Raspberry Pi

ผู้ดูแล Pi ทำเองหลังตกลง contract/ACL/identity กับทีม:

1. ติดตั้ง `sudo apt update` และ `sudo apt install mosquitto mosquitto-clients`; หา private IP ด้วย `hostname -I` และทำ DHCP reservation หากต้องการ IP คงที่
2. สร้าง password file ใหม่ด้วย `mosquitto_passwd` interactive และ ACL ตาม role ตรวจ version ก่อนย้าย hash เพราะ Mac รุ่นใหม่อาจใช้ hash ที่ Pi รุ่นเก่าอ่านไม่ได้
3. เพิ่ม listener ด้านล่าง ให้ service อ่าน password/ACL ได้ และตรวจ listener เดิมก่อน restart ไม่เปิด anonymous/public listener

```conf
listener 1883 PI_PRIVATE_IP
allow_anonymous false
password_file /etc/mosquitto/locker.passwords
acl_file /etc/mosquitto/locker.acl
persistence false
```

4. ทดสอบ auth/pub-sub ก่อน actuator เปลี่ยนเฉพาะ broker host/port/auth ใน local secrets ของ node และ gateway/tool แล้ว build/upload `locker_full` เอง topic/calibration ไม่ต้องเปลี่ยน ตรวจ acceptance ชุดเดิมและ end-to-end กับทีมก่อนอ้างว่า integration ผ่าน
