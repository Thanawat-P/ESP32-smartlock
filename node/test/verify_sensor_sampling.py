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
inline bool hxReady=true;inline int hxReads=0;
class HX711{public:
 float factor=0;long offset=0;
 void begin(int,int){} void set_scale(float f){factor=f;} void set_offset(long n){offset=n;}
 bool is_ready(){return hxReady;}
 float get_units(int n){assert(n==1);++hxReads;return (11358-offset)/factor;}
 long read(){++hxReads;return 11358;}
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
 assert(scale.offset==8823L&&fabsf(scale.factor-5762.6623f)<.001f);
 pollSensors();assert(hxReads==1&&wireRequests==1&&tempReads==0);
 assert(sensorData.motion.valid&&sensorData.weight.valid);
 assert(fabsf(sensorData.motion.value.ax-9.80665f)<.0001f);
 assert(fabsf(sensorData.motion.value.gx-.034906585f)<.00001f);
 assert(fabsf(sensorData.weight.value-.439901f)<.0001f);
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
 mpuReady=false;clockMs=4000;pollSensors();assert(!sensorData.motion.valid);
 for(auto&e:events)assert(e.type!="delay");
 puts("PASS");
}
'''.replace('SENSORS',str(p/'include/sensors.h'))
if __name__=='__main__':
    run_checks(source,'Acquisition scheduling, readiness, I2C failure, SI units, asynchronous temperature', sensor_stub='', extra_headers=headers)
