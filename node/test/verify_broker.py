#!/usr/bin/env python3
"""Isolated real Mosquitto tests, loopback only. No firmware or device commands."""
import importlib.util,os,pathlib,shutil,socket,subprocess,tempfile,time,uuid
ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('mqtt_test',ROOT/'scripts/mqtt_test.py');mqtt=importlib.util.module_from_spec(spec);spec.loader.exec_module(mqtt)
def main():
 broker=shutil.which('mosquitto') or '/opt/homebrew/sbin/mosquitto';passwd=shutil.which('mosquitto_passwd') or '/opt/homebrew/bin/mosquitto_passwd'
 if not pathlib.Path(broker).is_file() or not pathlib.Path(passwd).is_file():raise SystemExit('Missing dependency: brew install mosquitto')
 with tempfile.TemporaryDirectory(prefix='locker-broker-') as directory:
  root=pathlib.Path(directory);password=uuid.uuid4().hex;pw=root/'passwords';pw.write_text('gateway:'+password+'\nnode01:'+password+'\n');os.chmod(pw,0o600)
  subprocess.run([passwd,'-U',str(pw)],check=True,capture_output=True)
  with socket.socket() as probe:probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
  conf=root/'mosquitto.conf';conf.write_text(f'listener {port} 127.0.0.1\nallow_anonymous false\npassword_file {pw}\nacl_file {ROOT / "tools/mqtt/acl.example"}\npersistence false\n')
  def start():
   proc=subprocess.Popen([broker,'-c',str(conf)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
   for _ in range(30):
    if proc.poll() is not None:raise RuntimeError('Isolated broker exited')
    try:
     client=mqtt.Client('127.0.0.1',port,'gateway',password);client.close();return proc
    except (OSError,RuntimeError):time.sleep(.1)
   proc.terminate();proc.wait();raise RuntimeError('Broker startup timeout')
  proc=start()
  try:
   mqtt.self_test('127.0.0.1',port,'gateway',password)
   try:
    wrong=mqtt.Client('127.0.0.1',port,'gateway','incorrect');wrong.close();raise AssertionError('Bad password accepted')
   except RuntimeError:pass
   # Node may publish six data topics, gateway may receive them.
   listener=mqtt.Client('127.0.0.1',port,'gateway',password);listener.subscribe('locker/01/weight')
   device=mqtt.Client('127.0.0.1',port,'node01',password);device.subscribe('locker/01/command')
   for suffix in ('weight','temperature','motion','status','alert','ack'):
    watcher=mqtt.Client('127.0.0.1',port,'gateway',password);watcher.subscribe('locker/01/'+suffix)
    device.publish('locker/01/'+suffix,'{"probe":true}')
    assert watcher.message(3),'Authorized topic missing: '+suffix
    watcher.close()
   # Cross-role publishing is denied, not merely hidden by a subscriber ACL.
   while listener.message(.1):pass
   listener.publish('locker/01/weight','{"forbidden":true}')
   assert listener.message(.5) is None,'Gateway may not impersonate node telemetry'
   device.publish('locker/01/command','{"action":"unsupported"}')
   assert device.message(.5) is None,'Node may not publish its own command'
   listener.publish('locker/01/command','{"action":"unsupported"}')
   assert device.message(3),'Authorized gateway command did not reach node test client'
   try:
    anonymous=mqtt.Client('127.0.0.1',port);anonymous.close();raise AssertionError('Anonymous accepted')
   except RuntimeError:pass
   device.close();listener.close()
   proc.terminate();proc.wait(timeout=5);proc=start()
   mqtt.self_test('127.0.0.1',port,'gateway',password)
   print('BROKER PASS: authentication rejection, role ACL, broker restart/reconnect; no ESP32/Raspberry Pi tests performed')
  finally:proc.terminate();proc.wait(timeout=5)
if __name__=='__main__':main()
