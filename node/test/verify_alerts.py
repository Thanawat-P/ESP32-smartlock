#!/usr/bin/env python3
"""Deterministic local-alert checks of production headers/main, not physical accuracy."""
from verify_nonblocking import run_checks, p

source = r'''
#include "SOURCE"
#include <limits>
#include <vector>
#include <ArduinoJson.h>
inline std::vector<AlertEvent> alerts;
void capture(const AlertEvent& e){alerts.push_back(e);reportLocalAlert(e);}
void reset(){clockMs=0;initActuators();initSensors();initAlertManager(capture);alerts.clear();events.clear();Serial.output.clear();lastAuthorizedUnlock=0;lastSensorPublish=0;}
JsonDocument lastLog(){
 auto start=Serial.output.rfind("{\"event\":\"sustained_shake\"");
 if(start==std::string::npos)start=Serial.output.rfind("{\"kind\":\"local_alert\"");assert(start!=std::string::npos);
 auto end=Serial.output.find('\n',start);assert(end!=std::string::npos);
 JsonDocument doc;assert(!deserializeJson(doc,Serial.output.substr(start,end-start)));return doc;
}
int activeCount(AlertType type){int n=0;for(auto&e:alerts)if(e.type==type&&e.active)++n;return n;}
void evaluateAt(uint32_t t,bool authorized=false){clockMs=t;updateActuators();alertManager.update(sensorData,t,authorized);updateActuators();}
void motion(uint32_t t,float x=0,float y=0,float z=9.3f,float gx=0,float gy=0,float gz=0){
 sensorData.motion.value={x,y,z,gx,gy,gz,0,0,0};sensorData.motion.valid=true;
 sensorData.motion.timestamp=t;++sensorData.motion.sequence;evaluateAt(t);
}
void temperature(uint32_t t,float value){sensorData.temperature.value=value;sensorData.temperature.valid=true;sensorData.temperature.timestamp=t;++sensorData.temperature.sequence;evaluateAt(t);}
void weight(uint32_t t,float value,bool authorized=false){sensorData.weight.value=value;sensorData.weight.valid=true;sensorData.weight.timestamp=t;++sensorData.weight.sequence;evaluateAt(t,authorized);}
void baseline(uint32_t start=0){for(unsigned i=0;i<=2000;i+=20)motion(start+i);assert(alertManager.baselineReady);assert(fabsf(alertManager.baselineMagnitude-9.3f)<.001f);}
void noSolenoid(){for(auto&e:events)assert(!(e.type=="write"&&e.pin==SOLENOID_PIN&&e.value==SOLENOID_ACTIVE_LEVEL));}
int main(){
 reset();baseline();assert(alerts.empty());
 // One short impact and accidental rotation cannot activate an incident.
 motion(2020,0,0,15,0,3,0);
 for(unsigned t=2040;t<5500;t+=20)motion(t);
 assert(activeCount(AlertType::Tamper)==0);noSolenoid();
 // Time-aware gravity filtering uses actual dt, not an assumed fixed coefficient.
 reset();baseline();motion(2020,4,0,9.3f);
 float expectedGravity=(1-expf(-20.0f/GRAVITY_FILTER_TAU_MS))*4;
 assert(fabsf(alertManager.gravityX-expectedGravity)<.0001f);
 motion(2080,-4,0,9.3f);
 expectedGravity=expf(-60.0f/GRAVITY_FILTER_TAU_MS)*expectedGravity+(1-expf(-60.0f/GRAVITY_FILTER_TAU_MS))*(-4);
 assert(fabsf(alertManager.gravityX-expectedGravity)<.0001f);
 // Sustained alternating translation, zero gyro: OR condition is essential.
 reset();baseline();
 for(unsigned t=2020;t<=5000;t+=20)motion(t,((t/100)%2)?4:-4,0,9.3f);
 assert(activeCount(AlertType::Tamper)==1&&buzzerToneOn&&buzzerOwner==BuzzerOwner::TamperContinuous);
 assert(alertManager.incidentAcceleration&&!alertManager.incidentRotation);
 auto shakeLog=lastLog();assert(shakeLog["event"]=="sustained_shake");
 assert(alerts.back().hasMotion);
 auto saved=alerts.front();float savedPeak=saved.motion.accelPeak;
 alertManager.dynamicMagnitude=99;reportLocalAlert(saved);
 assert(fabsf(lastLog()["accel"]["peak"].as<float>()-savedPeak)<.001f);
 assert(lastLog()["accel"]["threshold"].as<float>()==2.0f);
 assert(lastLog()["gyro"].isNull());
 Serial.input="x\n";handleTestCommands();
 for(unsigned t=5020;t<=16000;t+=20)motion(t,((t/100)%2)?4:-4,0,9.3f);
 assert(activeCount(AlertType::Tamper)==1&&!buzzerTimed);
 // Automatic sound persists in ACTIVE and RECOVERY until a real clear.
 reset();baseline();
 for(unsigned t=2020;t<=5000;t+=20)motion(t,0,0,9.3f,0,2,0);
 assert(buzzerToneOn&&!buzzerTimed);
 for(unsigned t=5020;t<=6020;t+=20)motion(t);
 assert(alertManager.tamperState==TamperState::Recovery&&buzzerToneOn);
 for(unsigned t=6040;t<=7040;t+=20)motion(t);
 assert(alertManager.tamperState==TamperState::Normal&&!buzzerToneOn);
 // A new incident is audible even within the old 10 s timed-alert cooldown.
 for(unsigned t=7060;t<10000;t+=20)motion(t,0,0,9.3f,0,2,0);
 assert(buzzerToneOn);Serial.input="x\n";handleTestCommands();assert(!buzzerToneOn);
 beginTamperSound();assert(!buzzerToneOn); // Duplicate active reports cannot undo mute.
 // Manual ownership survives a tamper clear; manual b preempts tamper.
 endTamperSound();beginTamperSound();testBuzzer();updateActuators();
 assert(buzzerOwner==BuzzerOwner::ManualPulse);endTamperSound();assert(buzzerTimed);
 buzzerOn();beginTamperSound();endTamperSound();assert(buzzerOwner==BuzzerOwner::ManualContinuous);
 buzzerOff();noSolenoid();
 // Restore the original incident flow for short-pause checks.
 reset();baseline();for(unsigned t=2020;t<=16000;t+=20)motion(t,0,0,9.3f,0,2,0);
 // Pause less than 2 seconds must not clear; resumed rocking restarts recovery.
 for(unsigned t=16020;t<17500;t+=20)motion(t);
 assert(alertManager.tamperState!=TamperState::Normal);
 motion(17500,0,0,9.3,0,2,0);
 for(unsigned t=17520;t<=19540;t+=20)motion(t);
 assert(alertManager.tamperState==TamperState::Normal);
 int clears=0;for(auto&e:alerts)if(e.type==AlertType::Tamper&&!e.active)++clears;assert(clears==1);
 for(unsigned t=19560;t<22000;t+=20)motion(t);assert(activeCount(AlertType::Tamper)==1);noSolenoid();
 // Rotation-only and mixed motion each produce one unified incident.
 for(int combined=0;combined<2;++combined){
  reset();baseline();
  for(unsigned t=2020;t<5500;t+=20)motion(t,combined?(((t/100)%2)?4:-4):0,0,9.3,0,((t/100)%2)?2:-2,0);
  assert(activeCount(AlertType::Tamper)==1&&alertManager.incidentRotation);
  auto log=lastLog();assert(log["gyro"]["peak"].as<float>()==2.0f);
  assert(log["gyro"]["threshold"].as<float>()==1.5f);
  assert(log["accel"].isNull()==!bool(combined));
  assert(activeCount(AlertType::Rotation)==0&&activeCount(AlertType::Acceleration)==0);noSolenoid();
 }
 // Exactly two abnormal buckets do not qualify; three do, with coverage in all four.
 for(unsigned abnormal=2;abnormal<=3;++abnormal){
  reset();baseline();
  for(unsigned i=0;i<100;++i){unsigned bucket=i/25;motion(2020+i*20,0,0,9.3,0,bucket<abnormal?2:0,0);}
  motion(4020,0,0,9.3);
  assert(activeCount(AlertType::Tamper)==int(abnormal==3));noSolenoid();
 }
 // Invalid/missing samples cannot contribute coverage or clear an active incident.
 reset();baseline();
 for(unsigned t=2020;t<3500;t+=20)motion(t,0,0,9.3,0,2,0);
 sensorData.motion.valid=false;evaluateAt(3500);
 for(unsigned t=3520;t<4500;t+=20)motion(t,0,0,9.3,0,2,0);
 assert(activeCount(AlertType::Tamper)==0);
 for(unsigned t=4500;t<6500;t+=20)motion(t,0,0,9.3,0,2,0);
 assert(activeCount(AlertType::Tamper)==1);
 sensorData.motion.valid=false;evaluateAt(10000);assert(alertManager.tamperState==TamperState::Active);
 for(unsigned t=10020;t<11000;t+=20)motion(t);
 sensorData.motion.valid=false;evaluateAt(11000);assert(alertManager.tamperState==TamperState::Active);
 for(unsigned t=11020;t<13020;t+=20)motion(t);assert(alertManager.tamperState!=TamperState::Normal);
 motion(13020);assert(alertManager.tamperState==TamperState::Normal);noSolenoid();
 // Sparse samples never satisfy coverage, and brief tilt cannot bypass shake gating.
 reset();baseline();
 for(unsigned t=2100;t<7000;t+=100)motion(t,0,0,9.3,0,2,0);
 assert(activeCount(AlertType::Tamper)==0);
 reset();baseline();for(unsigned t=2020;t<6000;t+=20)motion(t,9.3,0,0);
 assert(activeCount(AlertType::Orientation)==0&&activeCount(AlertType::Tamper)==0);
 reset();baseline();for(unsigned t=2020;t<6000;t+=20)motion(t,0,0,-9.3f);
 assert(activeCount(AlertType::Tamper)==0); // One large flip must not be mistaken for sustained shaking.
 // Rollover-safe shaking and recovery.
 reset();baseline(0xffffe000u);
 uint32_t start=uint32_t(0xffffe000u+2020);
 for(unsigned i=0;i<10000;i+=20)motion(start+i,0,0,9.3,0,2,0);
 assert(activeCount(AlertType::Tamper)==1);
 for(unsigned i=10000;i<=12100;i+=20)motion(start+i);
 assert(alertManager.tamperState==TamperState::Normal);noSolenoid();
 // Temperature duration, reset threshold and invalid samples.
 reset();for(unsigned t=0;t<5000;t+=1000)temperature(t,45);
 assert(!alertManager.temperature.active);temperature(5000,45);assert(alertManager.temperature.active);
 assert(lastLog()["mpu"].isNull()); // Non-MPU alerts must not attach stale motion snapshots.
 temperature(6000,44);temperature(7000,45.2);assert(activeCount(AlertType::Temperature)==1);
 temperature(8000,43);assert(!alertManager.temperature.active);
 reset();for(unsigned t=0;t<=4000;t+=1000)temperature(t,50);
 temperature(4500,std::numeric_limits<float>::quiet_NaN());
 for(unsigned t=5000;t<10000;t+=1000)temperature(t,50);
 assert(!alertManager.temperature.active);temperature(10000,50);assert(alertManager.temperature.active);
 temperature(11000,-127);assert(alertManager.temperature.active); // Invalid cannot clear.
 temperature(12000,42);assert(!alertManager.temperature.active);
 reset();temperature(0,50);evaluateAt(5000);assert(!alertManager.temperature.active); // Stale cache cannot confirm.
 temperature(5000,50);temperature(6000,130);temperature(7000,-56);
 temperature(8000,std::numeric_limits<float>::infinity());assert(alerts.empty());
 // Invalid/stale motion resets baseline collection, not the frozen baseline.
 reset();for(unsigned t=0;t<=1000;t+=20)motion(t);
 motion(1020,0,0,std::numeric_limits<float>::quiet_NaN());assert(!alertManager.baselineReady);
 for(unsigned t=1040;t<=2040;t+=20)motion(t);assert(!alertManager.baselineReady);
 for(unsigned t=2060;t<=3040;t+=20)motion(t);assert(alertManager.baselineReady);
 sensorData.motion.valid=false;evaluateAt(4000);assert(alertManager.baselineReady);
 // Bounded pattern, cooldown, repeats and priority with manual controls.
 reset();assert(requestAlertBeep());updateActuators();assert(buzzerToneOn);
 clockMs=149;updateActuators();assert(buzzerToneOn);
 clockMs=150;updateActuators();assert(!buzzerToneOn&&buzzerTimed);
 clockMs=300;updateActuators();assert(buzzerToneOn);assert(!requestAlertBeep());
 clockMs=999;updateActuators();assert(buzzerTimed);
 clockMs=1000;updateActuators();assert(!buzzerTimed&&!buzzerToneOn);assert(!requestAlertBeep());
 clockMs=10000;assert(requestAlertBeep());updateActuators();
 testBuzzer();updateActuators();assert(buzzerOwner==BuzzerOwner::ManualPulse);
 clockMs=10250;updateActuators();assert(!buzzerTimed); // Alert does not resume.
 buzzerOn();assert(!requestAlertBeep());assert(buzzerOwner==BuzzerOwner::ManualContinuous);
 buzzerOff();clockMs=20000;testBuzzer();updateActuators();assert(!requestAlertBeep());
 stopActuators();noSolenoid();
 // Weight is never armed by default, and explicit reference must be valid/fresh.
 reset();weight(0,.44f);
 bool armed=alertManager.armWeightMonitoring(sensorData.weight,0);
 assert(armed==bool(ENABLE_WEIGHT_ALERTS));
 if(ENABLE_WEIGHT_ALERTS){
  weight(100,.501f);assert(activeCount(AlertType::Weight)==1);
  weight(150,.44f);weight(1000,.44f);assert(alertManager.weight.active); // A missing-data gap cannot count toward clear.
  weight(1100,.44f);weight(1200,.44f);weight(1300,.44f);assert(!alertManager.weight.active);
  weight(1400,.6f,true);assert(!alertManager.weightArmed);
  weight(1500,.8f);assert(activeCount(AlertType::Weight)==1);
  sensorData.weight.valid=false;assert(!alertManager.armWeightMonitoring(sensorData.weight,1500));
  weight(1600,.8f);assert(!alertManager.armWeightMonitoring(sensorData.weight,2200));
  reset();weight(0,.1f);assert(alertManager.armWeightMonitoring(sensorData.weight,0));
  assert(unlockLocker());updateActuators();stopActuators();
  loop();assert(!alertManager.weightArmed);assert(activeCount(AlertType::Weight)==0); // Access intent survives cancellation.
 }else{weight(100,.8f);assert(activeCount(AlertType::Weight)==0);noSolenoid();}
 // Sensor polling continues throughout an automatic beep, without network.
 reset();weightReads=motionReads=tempReads=0;assert(requestAlertBeep());
 for(unsigned i=0;i<100;i++){loop();clockMs+=9;}
 assert(motionReads>=40&&weightReads>=9&&tempReads>=1);
 loop();assert(!buzzerTimed);noSolenoid();
 // Rollover-safe stationary collection and temperature confirmation.
 reset();baseline(0xffffff00u);noSolenoid();
 reset();clockMs=0xffffff00u;assert(requestAlertBeep());updateActuators();
 clockMs+=1000;updateActuators();assert(!buzzerTimed&&!requestAlertBeep());
 clockMs+=9000;assert(requestAlertBeep());stopActuators();noSolenoid();
 reset();for(unsigned i=0;i<=5000;i+=1000)temperature(uint32_t(0xfffff000u+i),46);
 assert(activeCount(AlertType::Temperature)==1);noSolenoid();
 puts("PASS");
}
'''.replace('SOURCE', str(p/'src/locker_main.cpp'))

if __name__ == '__main__':
    run_checks(source, 'Local alerts / default weight disabled')
    run_checks(source, 'Local alerts / explicitly armed weight capability', extra_flags=('-DENABLE_WEIGHT_ALERTS=1',))
    run_checks(source, 'Local alerts / online environment without connectivity', net=1)

    tilt_source = source.split('int main(){')[0] + r'''int main(){
      reset();baseline();
      for(unsigned t=2020;t<3500;t+=20)motion(t,9.3,0,0);
      assert(activeCount(AlertType::Orientation)==1&&activeCount(AlertType::Tamper)==0);
      for(unsigned t=3500;t<3900;t+=20)motion(t);
      assert(!alertManager.orientation.active);noSolenoid();
    }'''
    run_checks(tilt_source, 'Optional tilt feature explicitly enabled', extra_flags=('-DENABLE_ORIENTATION_ALERTS=1',))
