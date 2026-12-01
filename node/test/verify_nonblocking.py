#!/usr/bin/env python3
"""Host checks of actual actuator/main/MQTT code with simulated I/O and clock.
Run after PlatformIO installs locker_full dependencies. Requires clang++.
No serial devices, credentials, or firmware uploads are used.
"""
from pathlib import Path
import tempfile, subprocess
p=Path(__file__).resolve().parents[1]
arduino=r'''
#pragma once
#include <string>
#include <vector>
#include <cstdio>
#include <cstdarg>
#include <cstring>
#include <cassert>
#define HIGH 1
#define LOW 0
#define INPUT 0
#define OUTPUT 1
using byte=unsigned char;
using String=std::string;
inline uint32_t clockMs=0;
inline unsigned long millis(){return clockMs;}
struct Event{std::string type; int pin,value; uint32_t time;};
inline std::vector<Event> events;
inline void digitalWrite(int p,int v){events.push_back({"write",p,v,clockMs});}
inline void pinMode(int p,int v){events.push_back({"mode",p,v,clockMs});}
inline void delay(unsigned long n){events.push_back({"delay",int(n),0,clockMs});clockMs+=n;}
inline double ledcSetup(int,double f,int){return f;}
inline void ledcAttachPin(int,int){}
inline double ledcWriteTone(int p,double f){events.push_back({"tone",p,int(f),clockMs});return f;}
struct SerialMock{
 size_t setTxBufferSize(size_t n){return n;}
 std::string input,output; void begin(int){} int available(){return input.size();}
 int read(){char c=input[0];input.erase(0,1);return c;}
 void print(const char*s){output+=s;}
 void println(int n){output+=std::to_string(n);}
 void println(const char*s){output+=s;output+='\n';}
 void printf(const char*f,...){char b[512];va_list a;va_start(a,f);vsnprintf(b,sizeof b,f,a);va_end(a);output+=b;}
};
inline SerialMock Serial;
struct ESPMock { uint64_t getEfuseMac(){return 0x123456789abcULL;} };inline ESPMock ESP;
'''
sensors=r'''
#pragma once
#define SENSORS_H
#include "config.h"
#include "sensor_data.h"
inline int weightReads=0,motionReads=0,tempReads=0;
inline SensorSnapshot sensorData;
inline uint32_t motionMaxGapMs=0,lastMotion=0,lastWeight=0,lastTemp=0;
inline bool sampledMotion=false,sampledWeight=false,sampledTemp=false;
inline void initSensors(){sensorData={};sampledMotion=sampledWeight=sampledTemp=false;}
inline void tareWeight(){}
inline void reportWeightDebug(){}
inline bool readWeight(float&w){++weightReads;w=.44;return true;}
inline bool readMotion(MotionData&m){++motionReads;m={0,0,9.3,0,0,0,9.3,0,0};return true;}
inline bool readTemperature(float&t){++tempReads;t=25;return true;}
inline void pollSensors(void(*service)()=nullptr){
 uint32_t now=millis();
 if(!sampledMotion||uint32_t(now-lastMotion)>=MOTION_SAMPLE_MS){
  sampledMotion=true;lastMotion=now;readMotion(sensorData.motion.value);
  sensorData.motion.valid=true;sensorData.motion.timestamp=now;++sensorData.motion.sequence;
 }
 if(service)service();
 if(!sampledWeight||uint32_t(now-lastWeight)>=WEIGHT_SAMPLE_MS){
  sampledWeight=true;lastWeight=now;readWeight(sensorData.weight.value);
  sensorData.weight.valid=true;sensorData.weight.timestamp=now;++sensorData.weight.sequence;
 }
 if(service)service();
 if(!sampledTemp||uint32_t(now-lastTemp)>=TEMPERATURE_SAMPLE_MS){
  sampledTemp=true;lastTemp=now;readTemperature(sensorData.temperature.value);
  sensorData.temperature.valid=true;sensorData.temperature.timestamp=now;++sensorData.temperature.sequence;
 }
 if(service)service();
}
'''
wifi=r'''
#pragma once
#define WL_CONNECTED 3
#define WIFI_STA 1
inline int wifiStatus=0,wifiAttempts=0,connects=0,networkCalls=0;
inline bool brokerUp=false,mqttUp=false;
inline void netCheck(){assert((SOLENOID_HOLD_MODE||!solenoidActive)&&!buzzerTimed);++networkCalls;}
struct WiFiMock{
 void mode(int){netCheck();} void setAutoReconnect(bool){netCheck();}
 int status(){return wifiStatus;}
 const char* localIP(){return "192.0.2.2";}
 void begin(const char*,const char*){netCheck();++wifiAttempts;}
};
inline WiFiMock WiFi;
class WiFiClient{public:void setTimeout(int){} void stop(){netCheck();mqttUp=false;}};
'''
pubsub=r'''
#pragma once
inline std::string incoming;
inline uint32_t callbackStall=0;
inline std::vector<std::string> published,publishedTopics;
inline std::vector<bool> retainedFlags;
inline bool publishOK=true,subscribeOK=true,bufferOK=true;
inline int subscriptions=0;
inline std::string willBody;inline bool willRetained=false;
class PubSubClient{
 void(*callback)(char*,byte*,unsigned)=nullptr;
public:
 PubSubClient(WiFiClient&){}
 void setServer(const char*,int){} void setCallback(void(*f)(char*,byte*,unsigned)){callback=f;}
 bool setBufferSize(int){return bufferOK;} void setSocketTimeout(int){} void setKeepAlive(int){}
 bool connected(){netCheck();return mqttUp;}
 bool connect(const char*,const char* =nullptr,const char* =nullptr,const char* =nullptr,int=0,bool retained=false,const char* will=nullptr){willBody=will?will:"";willRetained=retained;netCheck();++connects;clockMs+=1000;mqttUp=brokerUp;return mqttUp;}
 bool subscribe(const char*){netCheck();++subscriptions;return subscribeOK;}
 int state(){return -2;}
 bool publish(const char*topic,const char*body,bool retain=false){netCheck();if(!publishOK)return false;publishedTopics.push_back(topic);retainedFlags.push_back(retain);published.push_back(body);return true;}
 bool publish(const char*,const uint8_t*body,size_t n){netCheck();published.emplace_back((const char*)body,n);return true;}
 bool loop(){
  netCheck();
  if(!incoming.empty()){
   auto data=incoming;incoming.clear();char topic[]="locker/01/command";
   bool wasActive=solenoidActive;
   callback(topic,(byte*)data.data(),data.size());
   assert((!solenoidActive||wasActive)&&!buzzerTimed); // Never energize a new output inside the callback.
   clockMs+=callbackStall;
  }
  return true;
 }
};
'''
harness=r'''
#include "SOURCE"
void send(const char*s){Serial.input+=s;handleTestCommands();}
void clean(){stopActuators();initActuators();events.clear();Serial.input.clear();clockMs=0;lastSensorPublish=0;lastAuthorizedUnlock=0;initSensors();initAlertManager(reportLocalAlert);}
bool activeWrite(){for(auto&e:events)if(e.type=="write"&&e.pin==SOLENOID_PIN&&e.value==SOLENOID_ACTIVE_LEVEL)return true;return false;}
int main(){
#if ENABLE_NETWORK
 initMQTT(); // Production setup configures the buffer before any connection attempt.
#endif
 initActuators();assert(!activeWrite());
 events.clear();assert(unlockLocker());assert(!solenoidActive&&solenoidPending);assert(!activeWrite());
 updateActuators();assert(solenoidActive);assert(!unlockLocker());
 clockMs=499;updateActuators();assert(solenoidActive);assert(!unlockLocker());
 clockMs=500;updateActuators();assert(!solenoidActive);assert(!unlockLocker());
 clockMs=5499;assert(!unlockLocker());clockMs=5500;assert(unlockLocker());
 stopActuators();updateActuators();assert(!timedActuatorBusy()); // Cancels queued operations.
 clean();testBuzzer();updateActuators();assert(buzzerTimed);
 clockMs=100;testBuzzer();clockMs=249;updateActuators();assert(buzzerTimed);
 clockMs=250;updateActuators();assert(!buzzerTimed);
 clean();unlockLocker();testBuzzer();updateActuators();clockMs=100;send("x\r\n");
 assert(!timedActuatorBusy());updateActuators();assert(!solenoidActive);
 clean();send("solenoid\nbuzzer\nbs\n");assert(!timedActuatorBusy()&&!activeWrite());
 Serial.input=std::string(200,'q');handleTestCommands();assert(Serial.input.size()==136);Serial.input.clear();send("\n");
 clean();clockMs=0xffffff00u;unlockLocker();testBuzzer();updateActuators();
 clockMs+=250;updateActuators();assert(!buzzerTimed&&solenoidActive);
 clockMs+=250;updateActuators();assert(!solenoidActive);
 clean();weightReads=motionReads=tempReads=0;unlockLocker();testBuzzer();
#if ENABLE_NETWORK
 wifiStatus=0;
#endif
 for(int i=0;i<50;i++){loop();clockMs+=9;}
 assert(weightReads>=4&&motionReads>=20&&tempReads>=1);assert(solenoidActive);
 loop();assert(!solenoidActive&&!buzzerTimed);
 // Serial s is the same bounded pulse; repeats cannot extend it.
 clean();send("s\n");updateActuators();assert(solenoidActive);
 int beforeWeight=weightReads,beforeMotion=motionReads;
 clockMs=100;send("s\n");loop();assert(solenoidActive&&solenoidStartedAt==0);
 assert(weightReads>beforeWeight&&motionReads>beforeMotion);
 clockMs=499;updateActuators();assert(solenoidActive);
 clockMs=500;updateActuators();assert(!solenoidActive);
 send("s\n");assert(!solenoidPending); // Rest interval retained.
 clockMs=5500;send("s\n");assert(solenoidPending);
 send("x\n");updateActuators();assert(!solenoidActive&&!solenoidPending);
 initActuators();assert(!solenoidActive); // Reset never resumes a pulse.
 // Actuator functions never called delay; loop yields only one millisecond.
 for(auto&e:events)if(e.type=="delay")assert(e.pin==1);
#if ENABLE_NETWORK
 clean();wifiStatus=0;wifiAttempts=0;
 connectWiFi();assert(wifiAttempts==1);clockMs=9999;connectWiFi();assert(wifiAttempts==1);
 clockMs=10000;connectWiFi();assert(wifiAttempts==2);
 wifiStatus=WL_CONNECTED;connects=0;brokerUp=false;
 connectMQTT();assert(connects==1);connectMQTT();assert(connects==1);
 clockMs+=MQTT_RETRY_MS;connectMQTT();assert(connects==2);
 // A synchronous MQTT callback/ack may stall, but output is not yet energized.
 clean();initMQTT();wifiStatus=WL_CONNECTED;mqttUp=true;
 incoming=std::string("{\"action\":\"unlock\",\"command_id\":\"native-1\",\"session\":\"")+mqttSession+"\",\"issued_at_ms\":0,\"ttl_ms\":10000}";callbackStall=2000;
 mqttLoop();assert(solenoidPending&&!solenoidActive&&clockMs==2000);
 updateActuators();assert(solenoidActive&&solenoidStartedAt==2000);
 int before=networkCalls;wifiStatus=0;
 for(int i=0;i<49;i++){loop();clockMs+=9;}
 assert(solenoidActive&&networkCalls==before);
 clockMs=2500;loop();assert(!solenoidActive);
 // Secure envelopes keep existing action names; repeated command IDs are rejected.
 clean();wifiStatus=WL_CONNECTED;mqttUp=true;callbackStall=0;
 char topic[]="locker/01/command";
 std::string msg=std::string("{\"action\":\"unlock\",\"command_id\":\"native-2\",\"session\":\"")+mqttSession+"\",\"issued_at_ms\":0,\"ttl_ms\":10000}";
 mqttCallback(topic,(byte*)msg.data(),msg.size());updateActuators();
 clockMs=300;mqttCallback(topic,(byte*)msg.data(),msg.size());assert(solenoidStartedAt==0);
 clockMs=500;updateActuators();assert(!solenoidActive);
 msg="{\"action\":\"buzzer\",\"state\":\"on\"}";mqttCallback(topic,(byte*)msg.data(),msg.size());assert(!buzzerTimed);
 msg="{\"action\":\"buzzer\",\"state\":\"off\"}";mqttCallback(topic,(byte*)msg.data(),msg.size());
#endif
 puts("PASS");
}
'''.replace('SOURCE',str(p/'src/locker_main.cpp'))
def run_checks(source, label, net=0, extra_flags=(), sensor_stub=sensors, extra_headers=None):
    with tempfile.TemporaryDirectory(prefix='locker-host-',dir='/private/tmp') as directory:
        root=Path(directory)
        config=(p/'include/config.h').read_text().replace('#if __has_include("secrets.h")', '#if 0 // Never include credentials in host tests')
        headers={'Arduino.h':arduino,'sensors.h':sensor_stub,'WiFi.h':wifi,'PubSubClient.h':pubsub,'test.cpp':source,'config.h':config}
        headers['esp_system.h']='#pragma once\ninline unsigned esp_random(){static unsigned n=123;return ++n;}\n'
        headers.update(extra_headers or {})
        for name,text in headers.items():
            header = root / name
            header.parent.mkdir(parents=True, exist_ok=True)
            header.write_text(text)
        args=['clang++','-std=c++17','-DSENSOR_INTERVAL=100','-DACTUATOR_DIAGNOSTICS=1',f'-DENABLE_NETWORK={net}',*extra_flags,
              '-I'+str(root),'-I'+str(p/'include'),'-I'+str(p/'.pio/libdeps/locker_full/ArduinoJson/src'),str(root/'test.cpp'),'-o',str(root/'check')]
        result=subprocess.run(args,capture_output=True,text=True)
        assert result.returncode==0,result.stderr
        result=subprocess.run([str(root/'check')],capture_output=True,text=True)
        assert result.returncode==0,result.stderr
        print(label+': PASS')
        return result.stdout

if __name__=='__main__':
    for net in (0,1):
        run_checks(harness, ('ONLINE' if net else 'OFFLINE')+' non-blocking regression', net)
