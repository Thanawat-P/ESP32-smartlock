#!/usr/bin/env python3
"""Check actual acquisition/cache scheduling with simulated buses, not real timing."""
from verify_nonblocking import run_checks, p
headers = {
'Wire.h': r'''
#pragma once
inline bool wireError=false,shortRead=false;
inline int wireRequests=0,wireIndex=0,wireTimeout=0;
inline uint8_t wireBytes[14]={0x40,0,0,0,0,0,0,0,0,131,0,0,0,0};
struct WireMock{
 void begin(int,int){} void setTimeOut(int n){wireTimeout=n;}
 void beginTransmission(uint8_t){} void write(uint8_t){}
 int endTransmission(bool){return wireError?4:0;}
 size_t requestFrom(uint8_t,size_t,bool){++wireRequests;wireIndex=0;return shortRead?13:14;}
 int available(){return 14-wireIndex;} int read(){return wireBytes[wireIndex++];}
};inline WireMock Wire;
''',
'HX711.h': r'''
#pragma once
inline bool hxReady=true,hxForced=false;inline int hxReads=0;inline long hxRaw=11671;inline float hxValue=0;
class HX711{public:
 float factor=0;long offset=0;
 void begin(int,int){} void set_scale(float f){factor=f;} void set_offset(long n){offset=n;}
 bool is_ready(){return hxReady;}
 float get_units(int n){assert(n==1);++hxReads;return hxForced?hxValue:(hxRaw-offset)/factor;}
 long read(){++hxReads;return 11671;}
};
''',
'Adafruit_Sensor.h': '#pragma once\n',
'Adafruit_MPU6050.h': r'''
#pragma once
#define MPU6050_RANGE_2_G 0
#define MPU6050_RANGE_500_DEG 1
#define MPU6050_BAND_21_HZ 4
class Adafruit_MPU6050{public:
 bool begin(int,WireMock*){return true;}
 void setAccelerometerRange(int n){assert(n==0);}
 void setGyroRange(int n){assert(n==1);}
 void setFilterBandwidth(int){}
};
''',
'OneWire.h': '#pragma once\nclass OneWire{public:OneWire(int){}};\n',
'DallasTemperature.h': r'''
#pragma once
using DeviceAddress=uint8_t[8];
inline bool tempWait=true;inline int tempReads=0,addressSearches=0;
inline float tempValue=25;
class DallasTemperature{public:
 DallasTemperature(OneWire*){} void begin(){}
 void setWaitForConversion(bool b){tempWait=b;}
 bool getAddress(uint8_t*a,int){++addressSearches;a[0]=0x28;return true;}
 void requestTemperatures(){}
 float getTempC(const uint8_t*){++tempReads;return tempValue;}
};
'''
}
source=r'''
#include <Arduino.h>
#include "config.h"
#include "SENSORS"
#include <limits>
int main(){
 initSensors();assert(!tempWait&&wireTimeout==20);
 assert(scale.offset==9247L&&fabsf(scale.factor-5509.3939f)<.001f);
 pollSensors();assert(hxReads==1&&wireRequests==1&&tempReads==0);
 assert(sensorData.motion.valid&&sensorData.weight.valid);
 assert(fabsf(sensorData.motion.value.ax-9.80665f)<.0001f);
 assert(fabsf(sensorData.motion.value.gx-.034906585f)<.00001f);
 assert(fabsf(sensorData.weight.value-.440f)<.0001f);
 clockMs=19;pollSensors();assert(wireRequests==1&&hxReads==1);
 clockMs=20;pollSensors();assert(wireRequests==2&&hxReads==1);
 clockMs=100;pollSensors();assert(wireRequests==3&&hxReads==2);
 hxReady=false;clockMs=200;pollSensors();assert(hxReads==2&&sensorData.weight.sequence==2);
 assert(readingFresh(sensorData.weight,clockMs,WEIGHT_MAX_AGE_MS));
 wireError=true;clockMs=220;pollSensors();assert(!sensorData.motion.valid);
 wireError=false;shortRead=true;clockMs=240;pollSensors();assert(!sensorData.motion.valid);
 shortRead=false;clockMs=260;pollSensors();assert(sensorData.motion.valid);
 clockMs=749;pollSensors();assert(tempReads==0);
 assert(!readingFresh(sensorData.weight,clockMs,WEIGHT_MAX_AGE_MS));
 hxReady=true;pollSensors();assert(hxReads==3&&sensorData.weight.timestamp==749);
 clockMs=750;pollSensors();assert(tempReads==1&&sensorData.temperature.valid);
 clockMs=1749;pollSensors();assert(tempReads==1);
 clockMs=1750;tempValue=-127;pollSensors();assert(tempReads==2&&!sensorData.temperature.valid);
 clockMs=2750;tempValue=std::numeric_limits<float>::quiet_NaN();pollSensors();assert(!sensorData.temperature.valid);
 clockMs=3750;tempValue=50;pollSensors();assert(sensorData.temperature.valid&&tempReads==4);
 assert(addressSearches==1); // No repeated ROM searches.
 // Negative readings are preserved; plausible numbers do not prove connectivity.
 hxRaw=0;clockMs=3900;pollSensors();assert(sensorData.weight.valid&&sensorData.weight.value<0);
 for(float v:{10.0001f,NAN,INFINITY,-INFINITY}){
  hxForced=true;hxValue=v;clockMs+=100;pollSensors();assert(!sensorData.weight.valid);
 }
 for(float v:{-1.5310632f,-.008f,-.00001f,0.0f,.44f,5.1f,10.0f}){
  hxValue=v;clockMs+=100;pollSensors();assert(sensorData.weight.valid&&sensorData.weight.value==v);
 }
 assert(validTemperature(-55)&&validTemperature(125)&&!validTemperature(-55.01f)&&!validTemperature(125.01f));
 MotionData limits{100,-100,0,0,0,0,141.421f,131.615f,0};assert(validMotion(limits));
 limits.ax=100.01f;assert(!validMotion(limits));limits.ax=100;
 limits.magnitude=175.01f;assert(!validMotion(limits));limits.magnitude=175;
 limits.vibration=175.01f;assert(!validMotion(limits));limits.vibration=175;assert(validMotion(limits));
 mpuReady=false;clockMs+=100;pollSensors();assert(!sensorData.motion.valid);
 for(auto&e:events)assert(e.type!="delay");
 puts("PASS");
}
'''.replace('SENSORS',str(p/'include/sensors.h'))
integration = r'''
#include <Arduino.h>
#include "config.h"
#include "SENSORS"
#include "SOURCE"
JsonDocument status(){mqttStatus();JsonDocument d;assert(!deserializeJson(d,published.back()));return d;}
JsonDocument event(unsigned i){JsonDocument d;assert(i<mqttCount);assert(!deserializeJson(d,mqttOutbox[(mqttHead+i)%MQTT_OUTBOX_SIZE].body));return d;}
unsigned weightMessages(){unsigned n=0;for(auto& topic:publishedTopics)if(topic==TOPIC_WEIGHT)++n;return n;}
int main(){
 initActuators();initSensors();initAlertManager(reportLocalAlert);initMQTT();wifiStatus=WL_CONNECTED;mqttUp=true;
 hxReady=false;pollSensors();assert(!sensorData.weight.valid);checkMQTTSensorHealth();reportSensorData();
 assert(weightMessages()==0&&!status()["weight_valid"].as<bool>());
 clockMs=3000;pollSensors();checkMQTTSensorHealth();assert(mqttCount==1);
 assert(event(0)["event"]=="sensor_error"&&event(0)["sensor"]=="hx711"&&event(0)["state"]=="active");
 hxReady=true;hxRaw=11671;clockMs=3100;pollSensors();checkMQTTSensorHealth();assert(event(1)["state"]=="clear");
 assert(status()["weight_valid"].as<bool>());reportSensorData();assert(weightMessages()==1);
 hxReady=false;clockMs=3500;pollSensors();assert(status()["weight_valid"].as<bool>());
 clockMs=3601;pollSensors();checkMQTTSensorHealth();assert(!status()["weight_valid"].as<bool>()&&event(2)["state"]=="active");
 auto count=weightMessages();reportSensorData();assert(weightMessages()==count);
 clockMs=sensorData.weight.timestamp;pollSensors();assert(!sensorData.weight.valid&&!status()["weight_valid"].as<bool>()); // A full uptime wrap cannot resurrect aged-out weight.
 hxReady=true;hxForced=true;
 for(float v:{NAN,INFINITY,-INFINITY,10.0001f}){
  hxValue=v;clockMs+=100;pollSensors();assert(!sensorData.weight.valid&&!status()["weight_valid"].as<bool>());
  reportSensorData();assert(weightMessages()==count);
 }
 for(float v:{-1.5310632f,-.008f,-.00001f,0.0f,5.1f,10.0f}){
  hxValue=v;clockMs+=100;pollSensors();assert(status()["weight_valid"].as<bool>());
  reportSensorData();assert(weightMessages()==++count);
  bool matched=false;for(size_t i=published.size();i>0;--i)if(publishedTopics[i-1]==TOPIC_WEIGHT){
   JsonDocument weight;assert(!deserializeJson(weight,published[i-1]));
   assert(fabsf(weight["weight_kg"].as<float>()-v)<.000001f);matched=true;break;
  }assert(matched);
 }
 tempValue=125;clockMs+=1000;pollSensors();assert(status()["temperature_valid"].as<bool>());
 reportSensorData();bool hot=false;for(unsigned i=0;i<published.size();++i)if(publishedTopics[i]==TOPIC_TEMPERATURE){JsonDocument d;deserializeJson(d,published[i]);if(d["temperature_c"]==125)hot=true;}assert(hot);
 MotionData vibration{100,-100,0,0,0,0,141.421f,131.615f,0};publishMotion(vibration);
 JsonDocument motion;deserializeJson(motion,published.back());assert(motion["vibration_score"].as<float>()>10);
 puts("PASS");
}
'''.replace('SENSORS',str(p/'include/sensors.h')).replace('SOURCE',str(p/'src/locker_main.cpp'))

if __name__=='__main__':
    run_checks(source,'Acquisition scheduling, readiness, shared ranges, I2C failure, SI units, asynchronous temperature', sensor_stub='', extra_headers=headers)
    run_checks(integration,'Actual acquisition -> telemetry/status/health consistency; negative/zero/stale/over-range', net=1, sensor_stub='', extra_headers=headers)
