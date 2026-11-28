#!/usr/bin/env python3
"""Standard-library MQTT 3.1.1 validation. Actuator commands require explicit opt-in."""
import argparse,json,os,select,socket,struct,time,uuid,math

def utf(s):
 b=s.encode();return struct.pack('!H',len(b))+b
class Client:
 def __init__(self,host,port,user='',password='',will=None):
  self.sock=socket.create_connection((host,port),timeout=3);self.sock.settimeout(3);self.buffer=bytearray()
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
  raise TimeoutError('No SUBACK')
 def publish(self,topic,payload,retain=False):
  self.send(0x31 if retain else 0x30,utf(topic)+(payload.encode() if isinstance(payload,str) else payload))
 def message(self,timeout=1):
  kind,body=self.receive(timeout)
  if kind is None or kind>>4!=3:return None
  n=struct.unpack('!H',body[:2])[0];return body[2:2+n].decode(),body[2+n:].decode(),bool(kind&1)
 def close(self,graceful=True):
  if graceful:
   try:self.send(0xe0,b'')
   except OSError:pass
  self.sock.close()

def validate(topic,body):
 d=json.loads(body)
 if not isinstance(d,dict):raise ValueError('Payload must be a JSON object')
 suffix=topic.rsplit('/',1)[-1]
 required={'weight':{'device_id':str,'weight_kg':(int,float),'timestamp':int},'temperature':{'device_id':str,'temperature_c':(int,float),'timestamp':int},'motion':{'device_id':str,'timestamp':int,**{k:(int,float) for k in ('ax','ay','az','magnitude','vibration_score')}},'status':{'status':str},'alert':{'event':str,'state':str,'boot_id':str,'event_id':int,'timestamp':int},'ack':{'command_id':str,'action':str,'status':str,'reason':str,'physical_confirmed':bool,'timestamp':int}}
 for key,typ in required.get(suffix,{}).items():
  if key not in d or not isinstance(d[key],typ) or (isinstance(d[key],bool) and typ is not bool):raise ValueError('Invalid/missing field '+key)
 for value in d.values():
  if isinstance(value,float) and not math.isfinite(value):raise ValueError('Nonfinite number')
 return d

def self_test(host,port,user='',password=''):
 topic='locker/01/test/'+uuid.uuid4().hex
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
 p=argparse.ArgumentParser();p.add_argument('--broker',default='127.0.0.1');p.add_argument('--port',type=int,default=18884);p.add_argument('--duration',type=float,default=20);p.add_argument('--self-test',action='store_true');p.add_argument('--action',choices=['unlock','lock','buzzer']);p.add_argument('--state',choices=['on','off']);p.add_argument('--allow-actuators',action='store_true');p.add_argument('--invalid-tests',action='store_true');a=p.parse_args()
 user=os.getenv('MQTT_TEST_USERNAME','');password=os.getenv('MQTT_TEST_PASSWORD','')
 if a.action and not a.allow_actuators:p.error('Physical command requires --allow-actuators')
 if a.action=='buzzer' and not a.state:p.error('buzzer requires --state')
 if a.self_test:self_test(a.broker,a.port,user,password);return
 c=Client(a.broker,a.port,user,password);c.subscribe('locker/01/#');sent=False;lastPing=time.monotonic();end=time.monotonic()+a.duration
 try:
  if a.invalid_tests:
   for body in ('not-json','[]','{"action":9}','{"action":"unsupported"}'):
    c.publish('locker/01/command',body) # Never sends a legacy unlock as a supposedly safe negative test.
  while time.monotonic()<end:
   if time.monotonic()-lastPing>5:c.send(0xc0,b'');lastPing=time.monotonic()
   m=c.message(.5)
   if not m:continue
   topic,body,retained=m
   if topic.endswith('/command'):continue
   try:d=validate(topic,body)
   except (ValueError,TypeError) as e:print('INVALID',topic,str(e));continue
   print(topic,json.dumps(d,ensure_ascii=False), '[retained]' if retained else '')
   if a.action and not sent and topic=='locker/01/status' and not retained and d.get('status')=='online' and d.get('command_session'):
    command={'command_id':uuid.uuid4().hex,'session':d['command_session'],'issued_at_ms':d['timestamp'],'ttl_ms':5000,'action':a.action}
    if a.state:command['state']=a.state
    c.publish('locker/01/command',json.dumps(command));sent=True;print('COMMAND SENT (non-retained)',command['command_id'])
  if a.action and not sent:raise RuntimeError('No fresh online session status; command was not sent')
 finally:c.close()
if __name__=='__main__':main()
