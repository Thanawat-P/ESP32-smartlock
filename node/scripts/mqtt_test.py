#!/usr/bin/env python3
"""Standard-library MQTT 3.1.1 validation. Actuator commands require explicit opt-in."""
import argparse,json,os,select,socket,struct,time,uuid,math

def utf(s):
 b=s.encode();return struct.pack('!H',len(b))+b
class Client:
 def __init__(self,host,port,user='',password='',will=None):
  self.sock=socket.create_connection((host,port),timeout=3);self.sock.settimeout(3);self.buffer=bytearray();self.pending=[]
  flags=2|(128 if user else 0)|(64 if password else 0)|(36 if will else 0)
  payload=utf('locker-test-'+uuid.uuid4().hex[:12])
  if will:payload+=utf(will[0])+utf(will[1])
  if user:payload+=utf(user)
  if password:payload+=utf(password)
  self.send(0x10,utf('MQTT')+bytes([4,flags])+struct.pack('!H',15)+payload)
  kind,body=self.receive(3)
  if kind!=0x20 or body!=b'\x00\x00':raise RuntimeError('Broker rejected MQTT CONNECT/authentication')
 def send(self,kind,body):
  n=len(body);prefix=bytearray([kind])
  while True:
   v=n%128;n//=128;prefix.append(v|(128 if n else 0))
   if not n:break
  self.sock.sendall(prefix+body)
 def receive(self,timeout=1):
  deadline=time.monotonic()+timeout
  while True:
   if len(self.buffer)>=2:
    n=0;mul=1;i=1
    while i<len(self.buffer):
     v=self.buffer[i];n+=(v&127)*mul;i+=1
     if not v&128:
      if n>1048576:raise RuntimeError('Oversized test packet')
      if len(self.buffer)>=i+n:
       result=(self.buffer[0],bytes(self.buffer[i:i+n]));del self.buffer[:i+n];return result
      break
     if i>4:raise RuntimeError('Invalid remaining length')
     mul*=128
   left=deadline-time.monotonic()
   if left<=0:return None,None
   if select.select([self.sock],[],[],left)[0]:
    data=self.sock.recv(4096)
    if not data:raise ConnectionError('Broker disconnected')
    self.buffer.extend(data)
 def subscribe(self,topic):
  self.send(0x82,b'\x00\x01'+utf(topic)+b'\x00')
  end=time.monotonic()+3
  while time.monotonic()<end:
   kind,body=self.receive(1)
   if kind==0x90:
    if body[-1]==128:raise RuntimeError('Subscribe rejected by ACL')
    return
   if kind is not None and kind>>4==3:self.pending.append((kind,body))
  raise TimeoutError('No SUBACK')
 def publish(self,topic,payload,retain=False):
  self.send(0x31 if retain else 0x30,utf(topic)+(payload.encode() if isinstance(payload,str) else payload))
 def message(self,timeout=1):
  kind,body=self.pending.pop(0) if self.pending else self.receive(timeout)
  if kind is None or kind>>4!=3:return None
  n=struct.unpack('!H',body[:2])[0];return body[2:2+n].decode(),body[2+n:].decode(),bool(kind&1)
 def close(self,graceful=True):
  if graceful:
   try:self.send(0xe0,b'')
   except OSError:pass
  self.sock.close()

DEVICE_ID = 'ESP32_LOCKER_01'
REVISION = 'shared-v1'
ALERT_MAP = {
 'sustained_shake': ('tamper_detected','high','abnormal_subwindows'),
 'orientation_change': ('tamper_detected','high','deg'),
 'high_temperature': ('temperature_high','high','C'),
 'weight_change': ('weight_anomaly','medium','kg'),
 'sensor_failure': ('sensor_error','medium',None),
}
REJECTIONS = {'invalid_json','invalid_command_id','wrong_session','invalid_expiry',
 'expired_or_future','duplicate','dedup_capacity','unknown_action','invalid_buzzer_state',
 'solenoid_disabled','buzzer_disabled','busy_or_cooldown','invalid_buzzer_duration','buzzer_busy'}

def require(d,key,typ):
 if key not in d or not isinstance(d[key],typ) or (isinstance(d[key],bool) and typ is not bool):
  raise ValueError('Invalid/missing field '+key)
 return d[key]

def uint32(d,key,positive=False):
 value=require(d,key,int)
 if not (1 if positive else 0)<=value<=0xffffffff:raise ValueError('Invalid uint32 '+key)
 return value

def number(d,key,low=None,high=None):
 value=require(d,key,(int,float))
 try: finite=math.isfinite(value)
 except OverflowError: finite=False
 if not finite or (low is not None and value<low) or (high is not None and value>high):
  raise ValueError('Out of range '+key)
 return value

def hex_id(d,key):
 value=require(d,key,str)
 if len(value)!=16 or any(c not in '0123456789abcdefABCDEF' for c in value):raise ValueError('Invalid '+key)
 return value

def metadata(d):
 if require(d,'schema_version',int)!=1 or require(d,'device_id',str)!=DEVICE_ID or require(d,'locker_id',str)!='01':
  raise ValueError('Wrong metadata/identity')
 hex_id(d,'boot_id');uint32(d,'timestamp')

def finite_json(value):
 if isinstance(value,float) and not math.isfinite(value):raise ValueError('Nonfinite JSON number')
 if isinstance(value,dict):
  for v in value.values():finite_json(v)
 elif isinstance(value,list):
  for v in value:finite_json(v)

def validate(topic,body):
 d=json.loads(body)
 if not isinstance(d,dict):raise ValueError('Payload must be a JSON object')
 finite_json(d)
 suffix=topic.rsplit('/',1)[-1]
 if suffix in ('weight','temperature','motion'):
  if require(d,'device_id',str)!=DEVICE_ID:raise ValueError('Wrong device')
  uint32(d,'timestamp')
  if suffix=='weight':number(d,'weight_kg',high=10)
  elif suffix=='temperature':number(d,'temperature_c',-55,125)
  else:
   for k in ('ax','ay','az'):number(d,k,-100,100)
   for k in ('magnitude','vibration_score'):number(d,k,0,175)
   for k in ('gx','gy','gz','gyro_magnitude'):
    if k in d:number(d,k)
   if d.get('dynamic_accel') is not None:number(d,'dynamic_accel',0)
   if 'abnormal_windows' in d:
    if not 0<=require(d,'abnormal_windows',int)<=4:raise ValueError('Invalid windows')
   if 'baseline_ready' in d:require(d,'baseline_ready',bool)
   if 'tamper_state' in d and d['tamper_state'] not in ('NORMAL','ACTIVE','RECOVERY'):raise ValueError('Invalid tamper state')
 elif suffix=='status':
  status=require(d,'status',str)
  if status=='online':
   metadata(d)
   if require(d,'contract_revision',str)!=REVISION:raise ValueError('Unrecognized contract revision')
   hex_id(d,'command_session')
   if require(d,'tamper_state',str) not in ('NORMAL','ACTIVE','RECOVERY'):raise ValueError('Invalid tamper state')
   for key in ('orientation_alert','temperature_alert','weight_alert','motion_valid','weight_valid','temperature_valid'):require(d,key,bool)
   for key in ('outbox_dropped','publish_failures'):uint32(d,key)
  elif status=='offline':
   if require(d,'device_id',str)!=DEVICE_ID:raise ValueError('Wrong device')
   hex_id(d,'boot_id')
  elif status not in ('unlock_commanded','lock_commanded'):raise ValueError('Unknown status')
 elif suffix=='alert':
  metadata(d);uint32(d,'event_id',True)
  source=require(d,'source_event',str)
  if source not in ALERT_MAP:raise ValueError('Unknown source event')
  event,severity,unit=ALERT_MAP[source]
  if require(d,'event',str)!=event or require(d,'severity',str)!=severity:raise ValueError('Wrong event mapping/severity')
  if require(d,'state',str) not in ('active','clear'):raise ValueError('Invalid alert state')
  if unit is None:
   if require(d,'sensor',str) not in ('mpu6050','hx711','ds18b20'):raise ValueError('Invalid sensor')
   require(d,'reason',str)
   if any(k in d for k in ('value','threshold','unit')):raise ValueError('Sensor error must omit numeric measurement fields')
  else:
   number(d,'value');number(d,'threshold')
   if require(d,'unit',str)!=unit:raise ValueError('Wrong alert unit')
   for k in ('accel_peak','gyro_peak'):
    if k in d:number(d,k,0)
 elif suffix=='ack':
  metadata(d)
  for k in ('command_id','action','status','reason'):require(d,k,str)
  if require(d,'physical_confirmed',bool):raise ValueError('Unsupported physical confirmation')
  action,status,reason=d['action'],d['status'],d['reason']
  stages={
   'accepted': {('unlock','queued'),('buzzer','queued'),('lock','output_commanded'),('buzzer','output_commanded')},
   'started': {('unlock','relay_active'),('buzzer','buzzer_active')},
   'completed': {('unlock','pulse_finished'),('buzzer','beep_finished'),('lock','output_commanded'),('buzzer','output_commanded')},
   'cancelled': {('unlock','stopped_before_deadline'),('buzzer','stopped_before_deadline')},
  }
  if status=='rejected':
   if reason not in REJECTIONS:raise ValueError('Unknown rejection reason')
  elif (action,reason) not in stages.get(status,set()):raise ValueError('Invalid ACK stage/reason')
 return d

class StatusAnchor:
 """Command anchors are live full statuses, never retained/legacy/old revisions."""
 def __init__(self):self.status=None;self.received_at=0
 def observe(self,status,retained,now):
  self.status=None
  if retained or status.get('status')!='online':return
  validate('locker/01/status',json.dumps(status))
  self.status=dict(status);self.received_at=now
 def command(self,action,state=None,duration=None,now=None,command_id=None):
  now=time.monotonic() if now is None else now
  if self.status is None or not 0<=now-self.received_at<=2:
   raise ValueError('No full live shared-v1 status within 2000 ms')
  if action not in ('unlock','lock','buzzer'):raise ValueError('Unknown action')
  if action=='buzzer' and state not in ('on','off'):raise ValueError('Buzzer requires on/off')
  if action!='buzzer' and state is not None:raise ValueError('State only belongs to buzzer')
  if duration is not None and (action!='buzzer' or state!='on' or type(duration) is not int or not 100<=duration<=1000):
   raise ValueError('Duration only belongs to buzzer ON, integer 100..1000 ms')
  d={'command_id':command_id or uuid.uuid4().hex,'action':action,'session':self.status['command_session'],
     'issued_at_ms':self.status['timestamp'],'ttl_ms':5000}
  if state is not None:d['state']=state
  if duration is not None:d['duration_ms']=duration
  return d

def self_test(host,port,user='',password=''):
 topic='gateway/01/test/'+uuid.uuid4().hex
 sub=Client(host,port,user,password);sub.subscribe(topic+'/#')
 pub=Client(host,port,user,password);pub.publish(topic+'/value','{"ok":true}',True)
 m=sub.message(3);assert m and json.loads(m[1])=={'ok':True}
 late=Client(host,port,user,password);late.subscribe(topic+'/value');m=late.message(3);assert m and m[2]
 dying=Client(host,port,user,password,will=(topic+'/will','{"status":"offline"}'));dying.close(False)
 end=time.monotonic()+3;seen=False
 while time.monotonic()<end:
  m=sub.message(.5)
  if m and m[0]==topic+'/will':seen=True;break
 assert seen,'LWT not observed'
 pub.publish(topic+'/value','',True);pub.publish(topic+'/will','',True)
 for c in (sub,pub,late):c.close()
 print('BROKER PASS: CONNECT, QoS0 publish/subscribe, retained message, abrupt-disconnect LWT; no device commands sent')

def main():
 p=argparse.ArgumentParser()
 p.add_argument('--broker',default='127.0.0.1');p.add_argument('--port',type=int,default=18884)
 p.add_argument('--duration',type=float,default=20,help='Monitor duration, seconds')
 p.add_argument('--self-test',action='store_true');p.add_argument('--invalid-tests',action='store_true')
 p.add_argument('--action',choices=['unlock','lock','buzzer']);p.add_argument('--state',choices=['on','off'])
 p.add_argument('--duration-ms',type=int,help='Device-side buzzer ON duration, 100..1000 ms')
 p.add_argument('--allow-actuators',action='store_true');a=p.parse_args()
 if a.action and not a.allow_actuators:p.error('Physical command requires --allow-actuators')
 if a.action=='buzzer' and not a.state:p.error('buzzer requires --state')
 if a.state and a.action!='buzzer':p.error('state only belongs to buzzer')
 if a.duration_ms is not None and (a.action!='buzzer' or a.state!='on' or not 100<=a.duration_ms<=1000):
  p.error('duration-ms only belongs to buzzer ON, 100..1000 ms')
 if a.duration<=0 or (a.action and a.duration<13):p.error('Use positive monitor duration; commands need at least 13 seconds')
 user=os.getenv('MQTT_TEST_USERNAME','');password=os.getenv('MQTT_TEST_PASSWORD','')
 if a.self_test:self_test(a.broker,a.port,user,password);return
 c=Client(a.broker,a.port,user,password)
 for suffix in ('weight','temperature','motion','status','alert','ack'):c.subscribe('locker/01/'+suffix)
 anchor=StatusAnchor();sent=None;terminal=False;uncertain=False;progress=False
 began=time.monotonic();lastPing=began;end=began+a.duration;sent_at=None;sent_boot=None;sent_session=None
 try:
  if a.invalid_tests:
   for body in ('not-json','[]','{"action":9}','{"action":"unsupported"}'):
    c.publish('locker/01/command',body)
  while time.monotonic()<end:
   now=time.monotonic()
   if a.action and sent is None and now-began>=7:raise RuntimeError('No fresh shared-v1 status within 7 s; command NOT SENT')
   if sent is not None and not terminal and not uncertain and now-sent_at>=6:
    uncertain=True;print('UNCERTAIN: no terminal ACK within 6 s; no retry')
   if now-lastPing>5:c.send(0xc0,b'');lastPing=now
   m=c.message(.5)
   if not m:continue
   topic,body,retained=m
   if topic.endswith('/command'):continue
   try:d=validate(topic,body)
   except (ValueError,TypeError) as e:
    if topic=='locker/01/status':
     anchor.status=None
     if sent is not None and not terminal:uncertain=True;print('UNCERTAIN: invalid status while command pending; no retry')
    print('INVALID',topic,str(e));continue
   print(topic,json.dumps(d,ensure_ascii=False), '[retained]' if retained else '')
   if topic=='locker/01/status':
    if sent is not None and not terminal and ((d.get('status')=='offline' and d.get('boot_id')==sent_boot) or
       (not retained and d.get('status')=='online' and (d['boot_id']!=sent_boot or d['command_session']!=sent_session))):
     uncertain=True;print('UNCERTAIN: boot/session/offline changed; no retry')
    if d.get('status') in ('online','offline'):anchor.observe(d,retained,time.monotonic())
   if a.action and sent is None and anchor.status is not None:
    command=anchor.command(a.action,a.state,a.duration_ms,now=time.monotonic())
    sent_boot=anchor.status['boot_id'];sent_session=anchor.status['command_session']
    c.publish('locker/01/command',json.dumps(command),retain=False)
    sent=command;sent_at=time.monotonic();print('COMMAND SENT (non-retained)',command['command_id'])
   if sent is not None and topic=='locker/01/ack' and not retained and not terminal and not uncertain and (
      d['command_id']==sent['command_id'] and d['action']==sent['action'] and d['boot_id']==sent_boot):
    if d['status']=='completed':terminal=True;print('COMPLETED: firmware output only; physical_confirmed=false')
    elif d['status']=='cancelled':uncertain=True;print('UNCERTAIN: cancelled; output may have started; no retry')
    elif d['status'] in ('accepted','started'):progress=True
    elif d['status']=='rejected' and d['reason']!='duplicate':
     if progress:uncertain=True;print('UNCERTAIN: rejection contradicts earlier progress; no retry')
     else:terminal=True;print('REJECTED:',d['reason'])
  if sent is not None and not terminal:raise RuntimeError('Command outcome uncertain; do not retry automatically')
 finally:c.close()
if __name__=='__main__':main()
