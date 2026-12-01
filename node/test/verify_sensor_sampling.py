#!/usr/bin/env python3
"""Check actual acquisition/cache scheduling with simulated buses, not real timing."""
from verify_nonblocking import run_checks, p
headers = {
'Preferences.h': r'''
#pragma once
inline int32_t nvsZero = 7530;
inline unsigned nvsWrites = 0;
class Preferences {
public:
 bool begin(const char*, bool) { return true; }
 int32_t getInt(const char*, int32_t fallback) { return nvsZero ? nvsZero : fallback; }
 size_t putInt(const char*, int32_t value) { nvsZero = value; ++nvsWrites; return sizeof(value); }
 void end() {}
};
''',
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
inline bool hxReady=true;inline int hxReads=0;inline long hxRaw=10371;
class HX711{public:
 void begin(int,int){}
 bool is_ready(){return hxReady;}
 long read(){++hxReads;return hxRaw;}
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
 pollSensors();assert(hxReads==1&&wireRequests==1&&tempReads==0);
 assert(sensorData.motion.valid&&sensorData.weight.valid);
 assert(fabsf(sensorData.motion.value.ax-9.80665f)<.0001f);
 assert(fabsf(sensorData.motion.value.gx-.034906585f)<.00001f);
 assert(fabsf(sensorData.weight.value-.600f)<.0001f);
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
 hxRaw=7486;clockMs=3900;pollSensors();assert(sensorData.weight.valid&&sensorData.weight.value>.59f);
 hxRaw=7530;clockMs+=100;pollSensors();assert(sensorData.weight.valid&&sensorData.weight.value==0);
 hxRaw=0;clockMs+=100;pollSensors();assert(!sensorData.weight.valid);
 hxRaw=70000;clockMs+=100;pollSensors();assert(!sensorData.weight.valid);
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
 hxReady=true;hxRaw=10371;clockMs=3100;pollSensors();checkMQTTSensorHealth();assert(event(1)["state"]=="clear");
 assert(status()["weight_valid"].as<bool>());reportSensorData();assert(weightMessages()==1);
 hxReady=false;clockMs=3500;pollSensors();assert(status()["weight_valid"].as<bool>());
 clockMs=3601;pollSensors();checkMQTTSensorHealth();assert(!status()["weight_valid"].as<bool>()&&event(2)["state"]=="active");
 auto count=weightMessages();reportSensorData();assert(weightMessages()==count);
 clockMs=sensorData.weight.timestamp;pollSensors();assert(!sensorData.weight.valid&&!status()["weight_valid"].as<bool>()); // A full uptime wrap cannot resurrect aged-out weight.
 hxReady=true;
 for(long raw:{0L,70000L}){
  hxRaw=raw;clockMs+=100;pollSensors();assert(!sensorData.weight.valid&&!status()["weight_valid"].as<bool>());
  reportSensorData();assert(weightMessages()==count);
 }
 hxRaw=7486;clockMs+=100;pollSensors();assert(status()["weight_valid"].as<bool>());
 Serial.output.clear();size_t first=published.size();reportSensorData();
 assert(weightMessages()==count+1&&Serial.output.find("HX711 Weight: 0.000 kg")!=std::string::npos);
 assert(publishedTopics[first]==TOPIC_WEIGHT);
 JsonDocument weight;assert(!deserializeJson(weight,published[first]));
 assert(weight["weight_kg"].is<float>()&&weight["weight_kg"].as<float>()==0);
 tempValue=125;clockMs+=1000;pollSensors();assert(status()["temperature_valid"].as<bool>());
 reportSensorData();bool hot=false;for(unsigned i=0;i<published.size();++i)if(publishedTopics[i]==TOPIC_TEMPERATURE){JsonDocument d;deserializeJson(d,published[i]);if(d["temperature_c"]==125)hot=true;}assert(hot);
 MotionData vibration{100,-100,0,0,0,0,141.421f,131.615f,0};publishMotion(vibration);
 JsonDocument motion;deserializeJson(motion,published.back());assert(motion["vibration_score"].as<float>()>10);
 puts("PASS");
}
'''.replace('SENSORS',str(p/'include/sensors.h')).replace('SOURCE',str(p/'src/locker_main.cpp'))

baseline = r'''
#include "SENSORS"
#include "SOURCE"

void samples(long raw, unsigned count = 10) {
    hxRaw = raw;
    for (unsigned i = 0; i < count; ++i) {
        clockMs += 100;
        pollSensors();
    }
}
void tare() {
    Serial.input = "t\n";
    handleTestCommands();
}
int main() {
    nvsZero = 0;
    initActuators();
    initSensors();
    samples(8000);
    assert(!sensorData.weight.valid && nvsWrites == 0); // No guessing on first boot.
    tare();
    samples(10841, 3);
    assert(fabsf(sensorData.weight.value - .600f) < .001f);
    samples(10841, 120);
    assert(weightBaseline.baseline == 8000 && nvsWrites == 1);
    initSensors();
    samples(10841, 3);
    assert(weightBaseline.baseline == 8000 && fabsf(sensorData.weight.value - .600f) < .001f);
    samples(8000);
    assert(sensorData.weight.value == 0 && !weightBaseline.loaded);
    samples(7000);
    assert(!sensorData.weight.valid && weightBaseline.baseline == 8000);
    samples(7400, 1);
    tare();
    assert(nvsWrites == 1); // Mixed or unstable samples cannot set zero.
    samples(7000);
    alertManager.weightArmed = true;
    tare();
    assert(nvsWrites == 1); // An armed weight alarm cannot be cleared by tare.
    alertManager.weightArmed = false;
    tare();
    assert(weightBaseline.baseline == 7000 && nvsWrites == 2);
    samples(9841, 3);
    assert(fabsf(sensorData.weight.value - .600f) < .001f);
    samples(7000);
    assert(sensorData.weight.value == 0 && !weightBaseline.loaded);
    samples(7390, 1);
    assert(sensorData.weight.value == 0 && nvsWrites == 2); // Debounce rejects one spike.
    samples(7000, 1);
    samples(9841, 1);
    assert(sensorData.weight.value == 0 && weightBaseline.poolCount == 0);
    samples(9841, 1);
    assert(fabsf(sensorData.weight.value - .600f) < .001f && weightBaseline.poolCount == 1);
    samples(9936, 1);
    assert(fabsf(sensorData.weight.value - .610f) < .001f && weightBaseline.poolCount == 2);
    samples(10788, 2);
    assert(fabsf(sensorData.weight.value - .800f) < .001f && weightBaseline.poolCount == 1);
    samples(10835, 20);
    assert(fabsf(sensorData.weight.value - .810f) < .001f && weightBaseline.poolCount == 10);
    samples(8421, 2);
    assert(fabsf(sensorData.weight.value - .300f) < .001f && weightBaseline.poolCount == 1);
    samples(7000, 1);
    assert(sensorData.weight.value > .29f);
    samples(7000, 1);
    assert(sensorData.weight.value == 0 && weightBaseline.poolCount == 0);
    samples(7150, 2); // Between 20 g and 50 g: keep EMPTY, but leave alarm input available.
    assert(sensorData.weight.value == 0 && sensorData.fastWeight.valid && sensorData.fastWeight.value > .03f);
    samples(9841, 2);
    assert(fabsf(sensorData.weight.value - .600f) < .001f && weightBaseline.poolCount == 1);
    puts("PASS");
}
'''.replace('SENSORS',str(p/'include/sensors.h')).replace('SOURCE',str(p/'src/locker_main.cpp'))

if __name__=='__main__':
    run_checks(source,'Acquisition scheduling, readiness, shared ranges, I2C failure, SI units, asynchronous temperature', sensor_stub='', extra_headers=headers)
    run_checks(integration,'Actual acquisition -> telemetry/status/health consistency; negative/zero/stale/over-range', net=1, sensor_stub='', extra_headers=headers)
    run_checks(baseline, 'Manual tare, drift, frozen loaded baseline, reboot and noise', sensor_stub='', extra_headers=headers)
