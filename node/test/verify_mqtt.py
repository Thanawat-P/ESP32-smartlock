#!/usr/bin/env python3
"""Production MQTT code, simulated network/GPIO; no ESP32 or broker needed."""
import json,pathlib
from verify_nonblocking import run_checks,p
source=r'''
#include "SOURCE"
#include <limits>
JsonDocument queued(unsigned offset=0){JsonDocument d;assert(offset<mqttCount);assert(!deserializeJson(d,mqttOutbox[(mqttHead+offset)%MQTT_OUTBOX_SIZE].body));return d;}
JsonDocument lastPublished(){JsonDocument d;assert(!published.empty());assert(!deserializeJson(d,published.back()));return d;}
JsonDocument lastAck(){for(unsigned i=mqttCount;i>0;--i){auto& e=mqttOutbox[(mqttHead+i-1)%MQTT_OUTBOX_SIZE];if(!strcmp(e.topic,TOPIC_ACK)){JsonDocument d;assert(!deserializeJson(d,e.body));return d;}}assert(false);return JsonDocument();}
void reset(){clockMs=0;initActuators();initSensors();initAlertManager(reportLocalAlert);mqttHead=mqttCount=mqttDropped=mqttPublishFailures=0;mqttPulseTracked=mqttPulseStarted=mqttBeepTracked=mqttBeepStarted=false;mqttStatusDue=true;mqttLastStatus=0;mqttPublishedState=UINT16_MAX;for(auto& e:mqttSeen)e.used=false;published.clear();publishedTopics.clear();retainedFlags.clear();wifiStatus=WL_CONNECTED;mqttUp=true;publishOK=subscribeOK=bufferOK=true;initMQTT();events.clear();}
std::string envelope(const char* id,const char* action,const char* state="",uint32_t issued=UINT32_MAX,uint32_t ttl=5000){JsonDocument d;d["command_id"]=id;d["action"]=action;d["session"]=mqttSession;d["issued_at_ms"]=issued==UINT32_MAX?uint32_t(millis()):issued;d["ttl_ms"]=ttl;if(*state)d["state"]=state;std::string s;serializeJson(d,s);return s;}
void command(std::string s){char topic[]="locker/01/command";mqttCallback(topic,(byte*)s.data(),s.size());}
void example(const char* topic,const char* body){printf("EXAMPLE %s %s\n",topic,body);}
void exampleAck(){auto d=lastAck();std::string body;serializeJson(d,body);example(TOPIC_ACK,body.c_str());}
std::string beep(const char* id,const char* value="250",const char* state="on",const char* action="buzzer"){
 auto body=envelope(id,action,state);JsonDocument d;assert(!deserializeJson(d,body));
 d["duration_ms"]=serialized(value);body.clear();serializeJson(d,body);return body;
}
int main(){
 reset();float value=.1234567f;publishWeight(value);auto w=lastPublished();assert(fabsf(w["weight_kg"].as<float>()-value)<.0000001f);assert(!retainedFlags.back());example(TOPIC_WEIGHT,published.back().c_str());
 size_t n=published.size();publishWeight(-.008f);publishWeight(NAN);publishWeight(INFINITY);publishWeight(-INFINITY);publishWeight(10.0001f);publishTemperature(-127);assert(published.size()==n);
 publishTemperature(25.5);example(TOPIC_TEMPERATURE,published.back().c_str());
 MotionData m{0,0,9.3f,.1f,.2f,.3f,9.3f,.50665f,.374f};publishMotion(m);auto motion=lastPublished();assert(motion["gx"].as<float>()==.1f&&motion["vibration_score"].as<float>()==m.vibration);example(TOPIC_MOTION,published.back().c_str());
 publishOK=false;n=published.size();publishWeight(1);assert(mqttPublishFailures==1&&published.size()==n);publishOK=true;
 // Commands without the fresh-session safety envelope cannot actuate.
 for(auto bad:{"not-json","[]","{\"action\":\"unlock\"}","{\"action\":9}"}){command(bad);assert(lastAck()["status"]=="rejected");assert(!solenoidPending);}
 command(envelope("future","unlock","",1));assert(lastAck()["reason"]=="expired_or_future");
 clockMs=6000;command(envelope("stale","unlock","",0,5000));assert(lastAck()["status"]=="rejected");
 command(envelope("badttl","unlock","",6000,10001));assert(lastAck()["status"]=="rejected");
 auto message=envelope("oldsession","unlock");JsonDocument d;deserializeJson(d,message);d["session"]="prior-connection";message.clear();serializeJson(d,message);command(message);assert(lastAck()["reason"]=="wrong_session");
 reset();std::string good=envelope("pulse-1","unlock");example(TOPIC_COMMAND,good.c_str());command(good);assert(solenoidPending&&!solenoidActive);assert(lastAck()["status"]=="accepted");example(TOPIC_ACK,mqttOutbox[mqttHead].body);
 command(good);assert(lastAck()["reason"]=="duplicate");updateActuators();serviceMQTTActuatorEvents();assert(lastAck()["status"]=="started");example(TOPIC_ACK,mqttOutbox[(mqttHead+mqttCount-1)%MQTT_OUTBOX_SIZE].body);
 clockMs=300;command(envelope("pulse-2","unlock"));assert(lastAck()["reason"]=="busy_or_cooldown");assert(solenoidStartedAt==0);
 clockMs=500;updateActuators();serviceMQTTActuatorEvents();assert(lastAck()["status"]=="completed");example(TOPIC_ACK,mqttOutbox[(mqttHead+mqttCount-1)%MQTT_OUTBOX_SIZE].body);assert(!lastAck()["physical_confirmed"].as<bool>());
 command(envelope("cooldown","unlock"));assert(lastAck()["status"]=="rejected");
 reset();command(envelope("cancel","unlock"));updateActuators();serviceMQTTActuatorEvents();clockMs=100;stopActuators();serviceMQTTActuatorEvents();assert(lastAck()["status"]=="cancelled");
 command(envelope("lock","lock"));assert(lastAck()["status"]=="completed");example(TOPIC_COMMAND,envelope("fixture-lock","lock").c_str());exampleAck();
 example(TOPIC_COMMAND,envelope("on","buzzer","on").c_str());command(envelope("on","buzzer","on"));assert(buzzerOwner==BuzzerOwner::ManualContinuous);exampleAck();
 example(TOPIC_COMMAND,envelope("off","buzzer","off").c_str());command(envelope("off","buzzer","off"));assert(!buzzerToneOn);exampleAck();
 command(envelope("state","buzzer","other"));assert(lastAck()["reason"]=="invalid_buzzer_state");
 command(envelope("unknown","unknown"));assert(lastAck()["reason"]=="unknown_action");
 // Reject incorrect JSON types; support unsigned millis rollover.
 reset();auto typed=envelope("types","unlock");JsonDocument types;deserializeJson(types,typed);types["issued_at_ms"]="0";typed.clear();serializeJson(types,typed);command(typed);assert(lastAck()["reason"]=="invalid_expiry"&&!solenoidPending);
 clockMs=10;command(envelope("rollover","unlock","",UINT32_MAX-10,100));assert(solenoidPending);stopActuators();
 // A failed packet-buffer allocation disables MQTT, not local processing.
 reset();bufferOK=false;initMQTT();int attempts=connects;mqttUp=false;mqttLoop();assert(connects==attempts&&!mqttConfigured);
 // Failed subscription send tears down transport and obeys the retry schedule.
 reset();mqttUp=false;brokerUp=true;subscribeOK=false;clockMs=50000;connectMQTT();assert(!mqttUp);attempts=connects;connectMQTT();assert(connects==attempts);
 // Do not evict live dedup entries: saturation rejects new commands safely.
 reset();for(int i=0;i<32;++i){std::string id="id-"+std::to_string(i);command(envelope(id.c_str(),"buzzer","off"));}
 command(envelope("full","unlock"));assert(lastAck()["reason"]=="dedup_capacity"&&!solenoidPending);
 assert(mqttDropped>0);clockMs=10001;command(envelope("expired","unlock","",0,10000));assert(!solenoidPending);
 // New session on reconnect invalidates retained/replayed old envelopes; restore subscriptions.
 reset();std::string bootBefore=mqttBoot,sessionBefore=mqttSession;std::string old=envelope("retained-old","unlock");mqttUp=false;brokerUp=true;int before=subscriptions;connectMQTT();assert(subscriptions==before+1&&willRetained&&bootBefore==mqttBoot&&sessionBefore!=mqttSession);assert(willBody.find("offline")!=std::string::npos);example("LWT",willBody.c_str());
 auto status=lastPublished();assert(status["status"]=="online"&&status["command_session"]==mqttSession);assert(retainedFlags.back());example(TOPIC_STATUS,published.back().c_str());
 command(old);assert(lastAck()["reason"]=="wrong_session"&&!solenoidPending);
 // Alert history is bounded, nonretained, and retains occurrence time, not current state.
 reset();mqttUp=false;AlertEvent event{AlertType::Tamper,true,3,3,123};queueMQTTAlert(event);event.active=false;event.timestamp=456;queueMQTTAlert(event);
 assert(queued()["state"]=="active"&&queued(1)["state"]=="clear");example(TOPIC_ALERT,mqttOutbox[mqttHead].body);
 alertManager.tamperState=TamperState::Normal;mqttUp=true;mqttStatus();assert(lastPublished()["tamper_state"]=="NORMAL");
 publishOK=false;unsigned count=mqttCount;mqttLoop();assert(mqttCount==count);publishOK=true;mqttLoop();assert(mqttCount==count-1&&!retainedFlags.back());
 // A network failure during a pulse never enters blocking network I/O.
 reset();command(envelope("network-fail","unlock"));updateActuators();serviceMQTTActuatorEvents();int calls=networkCalls;wifiStatus=0;clockMs=499;mqttLoop();assert(networkCalls==calls&&solenoidActive);clockMs=500;updateActuators();assert(!solenoidActive);
 // Shared-v1 timed buzzer is queued, bounded and observed with original IDs.
 reset();auto timed=beep("beep-1");example(TOPIC_COMMAND,timed.c_str());command(timed);
 assert(buzzerPending&&!buzzerTimed&&lastAck()["status"]=="accepted");exampleAck();
 updateActuators();serviceMQTTActuatorEvents();assert(lastAck()["reason"]=="buzzer_active");exampleAck();
 clockMs=100;command(beep("beep-busy"));assert(lastAck()["reason"]=="buzzer_busy");
 command(timed);assert(lastAck()["reason"]=="duplicate"&&buzzerStartedAt==0);
 int beepCalls=networkCalls;wifiStatus=0;clockMs=249;mqttLoop();assert(networkCalls==beepCalls&&buzzerTimed);
 clockMs=250;updateActuators();serviceMQTTActuatorEvents();assert(!buzzerToneOn&&!buzzerTimed);
 assert(lastAck()["status"]=="completed"&&lastAck()["reason"]=="beep_finished"&&lastAck()["timestamp"]==250);exampleAck();
 // Stop timestamp is captured at cancellation, even if observation is delayed.
 reset();command(beep("cancel-beep"));updateActuators();clockMs=100;stopActuators();clockMs=1000;
 serviceMQTTActuatorEvents();assert(lastAck()["status"]=="cancelled"&&lastAck()["timestamp"]==100);exampleAck();
 reset();command(beep("pending-stop"));stopActuators();serviceMQTTActuatorEvents();
 assert(!remoteBeep.started&&lastAck()["status"]=="cancelled"&&!buzzerToneOn);
 unsigned settled=mqttCount;serviceMQTTActuatorEvents();assert(mqttCount==settled);
 reset();command(beep("serial-stop"));Serial.input="x\n";handleTestCommands();serviceMQTTActuatorEvents();
 assert(lastAck()["status"]=="cancelled"&&!buzzerToneOn); // Handler services pending output before parsing the complete line.
 // OFF and manual beep cancel the earlier timed ID; the new operation stays separate.
 reset();command(beep("off-target"));updateActuators();serviceMQTTActuatorEvents();clockMs=50;
 command(envelope("explicit-off","buzzer","off"));assert(!buzzerToneOn&&!mqttBeepTracked);
 bool cancelled=false;for(unsigned i=0;i<mqttCount;++i){auto q=queued(i);if(q["command_id"]=="off-target"&&q["status"]=="cancelled")cancelled=true;}assert(cancelled);
 reset();command(beep("manual-preempt"));updateActuators();clockMs=50;Serial.input="b\n";handleTestCommands();updateActuators();serviceMQTTActuatorEvents();
 assert(lastAck()["status"]=="cancelled"&&buzzerOwner==BuzzerOwner::ManualPulse);
 // Timed beep never takes another owner, including an active but muted tamper incident.
 reset();beginTamperSound();command(beep("tamper-busy"));assert(lastAck()["reason"]=="buzzer_busy"&&buzzerOwner==BuzzerOwner::TamperContinuous);
 buzzerOff();command(beep("muted-tamper"));assert(lastAck()["reason"]=="buzzer_busy"&&!buzzerToneOn);
 endTamperSound();buzzerOn();command(beep("continuous-busy"));assert(lastAck()["reason"]=="buzzer_busy"&&buzzerOwner==BuzzerOwner::ManualContinuous);
 buzzerOff();testBuzzer();command(beep("manual-busy"));assert(lastAck()["reason"]=="buzzer_busy");
 reset();requestAlertBeep();command(beep("pattern-busy"));assert(lastAck()["reason"]=="buzzer_busy"&&buzzerOwner==BuzzerOwner::Alert);
 reset();command(beep("new-tamper"));updateActuators();beginTamperSound();serviceMQTTActuatorEvents();
 assert(lastAck()["status"]=="cancelled"&&buzzerOwner==BuzzerOwner::TamperContinuous); // A new local alarm can preempt remote beep.
 // All duration boundaries/types rejected before output; no hidden continuous fallback.
 reset();int badIndex=0;for(const char* value:{"99","1001","-1","250.0","true","null","\"250\""}){
  auto id="duration-"+std::to_string(badIndex++);command(beep(id.c_str(),value));
  assert(lastAck()["reason"]=="invalid_buzzer_duration"&&!buzzerPending&&!buzzerToneOn);exampleAck();
 }
 for(const char* action:{"unlock","lock"}){
  auto body=envelope(action,action);JsonDocument bad;deserializeJson(bad,body);bad["duration_ms"]=250;body.clear();serializeJson(bad,body);command(body);
  assert(lastAck()["reason"]=="invalid_buzzer_duration"&&!solenoidPending);
 }
 command(beep("duration-off","250","off"));assert(lastAck()["reason"]=="invalid_buzzer_duration");
 for(uint32_t length:{100u,1000u}){
  reset();command(beep("boundary",std::to_string(length).c_str()));updateActuators();clockMs=length-1;updateActuators();assert(buzzerTimed);
  clockMs=length;updateActuators();serviceMQTTActuatorEvents();assert(lastAck()["reason"]=="beep_finished");
 }
 reset();clockMs=0xfffffff0u;command(beep("beep-wrap"));updateActuators();clockMs+=249;updateActuators();assert(buzzerTimed);
 ++clockMs;updateActuators();serviceMQTTActuatorEvents();assert(lastAck()["reason"]=="beep_finished"&&!buzzerToneOn);
 // Parser and packet size boundaries, including a maximal legal ID.
 reset();command(std::string(769,'x'));assert(lastAck()["reason"]=="invalid_json"&&!solenoidPending);
 auto longId=std::string(48,'a');command(envelope(longId.c_str(),"buzzer","off"));assert(lastAck()["status"]=="completed");
 command(envelope(std::string(49,'b').c_str(),"unlock"));assert(lastAck()["reason"]=="invalid_command_id");
 // Critical strings reject an embedded NUL suffix instead of accepting a C-string prefix.
 reset();auto nul=envelope("nul-action","unlock");auto at=nul.find("\"unlock\"");nul.replace(at,8,"\"unlock\\u0000suffix\"");command(nul);
 assert(lastAck()["reason"]=="unknown_action"&&!solenoidPending);
 auto nulId=envelope("nul-id","unlock");at=nulId.find("nul-id");nulId.replace(at,6,"nul-id\\u0000suffix");command(nulId);assert(lastAck()["reason"]=="invalid_command_id");
 // Canonical alert mapping preserves source, severity, transition identities and occurrence time.
 reset();const AlertType alertTypes[]={AlertType::Tamper,AlertType::Orientation,AlertType::Temperature,AlertType::Weight};
 const char* names[]={"tamper_detected","tamper_detected","temperature_high","weight_anomaly"};
 for(unsigned i=0;i<4;++i){
  const float thresholds[]={SHAKE_MIN_ABNORMAL_WINDOWS,ORIENTATION_THRESHOLD_DEG,TEMPERATURE_ALERT_C,WEIGHT_CHANGE_THRESHOLD_KG};
  const float values[]={3,25,46,.06f};
  AlertEvent e{alertTypes[i],true,values[i],thresholds[i],123};e.motion.accelPeak=2.8f;e.motion.gyroPeak=1.7f;
  queueMQTTAlert(e);auto active=queued(mqttCount-1);assert(active["event"]==names[i]&&active["source_event"]==alertName(alertTypes[i]));
  assert(active["severity"]==(alertTypes[i]==AlertType::Weight?"medium":"high"));example(TOPIC_ALERT,mqttOutbox[(mqttHead+mqttCount-1)%MQTT_OUTBOX_SIZE].body);
  e.active=false;e.timestamp=456;e.value=alertTypes[i]==AlertType::Temperature?42:0;queueMQTTAlert(e);auto clear=queued(mqttCount-1);assert(clear["event_id"].as<uint32_t>()!=active["event_id"].as<uint32_t>()&&clear["timestamp"]==456);
  example(TOPIC_ALERT,mqttOutbox[(mqttHead+mqttCount-1)%MQTT_OUTBOX_SIZE].body);
 }
 unsigned prior=mqttCount;queueMQTTAlert({AlertType::Acceleration,true,4,3,500});assert(mqttCount==prior); // No unapproved source mapping.
 mqttEventSequence=UINT32_MAX;queueMQTTAlert({AlertType::Tamper,true,3,3,501});assert(queued(mqttCount-1)["event_id"]==1);
 // Production main loop samples sensors throughout a remote beep, without network I/O.
 reset();command(beep("sampling-beep"));wifiStatus=0;int mBefore=motionReads,wBefore=weightReads;
 for(unsigned i=0;i<25;++i){loop();clockMs+=9;}
 loop();assert(!buzzerToneOn&&motionReads-mBefore>=12&&weightReads-wBefore>=2);
 // Full status revision, consistent value validation, and RECOVERY changes before health grace.
 reset();sensorData.weight.valid=true;sensorData.weight.value=10.0001f;mqttStatus();
 auto full=lastPublished();assert(full["contract_revision"]=="shared-v1"&&!full["weight_valid"].as<bool>()&&full["orientation_alert"].is<bool>());
 sensorData.weight.value=.44f;checkMQTTSensorHealth();assert(mqttStatusDue);mqttStatus();assert(lastPublished()["weight_valid"].as<bool>());
 alertManager.tamperState=TamperState::Recovery;checkMQTTSensorHealth();assert(mqttStatusDue);mqttStatus();assert(lastPublished()["tamper_state"]=="RECOVERY");
 alertManager.orientation.active=true;mqttStatus();assert(lastPublished()["orientation_alert"].as<bool>()==bool(ENABLE_ORIENTATION_ALERTS));
 mqttDropped=mqttPublishFailures=UINT32_MAX;mqttStatus();assert(published.back().size()<768);
 for(const auto& body:published)assert(body.size()+strlen(TOPIC_TEMPERATURE)+7<=MQTT_PACKET_BYTES);
 // Failed current snapshot is a barrier: never drain old history ahead of it.
 reset();queueMQTTAlert({AlertType::Tamper,true,3,3,1});publishOK=false;mqttStatusDue=true;auto held=mqttCount;mqttLoop();assert(mqttCount==held);
 publishOK=true;mqttLoop();assert(mqttCount==held-1&&retainedFlags[retainedFlags.size()-2]);
 // Health events represent invalid/stale availability, not a physical diagnosis.
 reset();checkMQTTSensorHealth();clockMs=3000;sensorData.weight.valid=sensorData.temperature.valid=true;sensorData.temperature.value=25;sensorData.weight.timestamp=sensorData.temperature.timestamp=clockMs;checkMQTTSensorHealth();assert(queued()["event"]=="sensor_error");example(TOPIC_ALERT,mqttOutbox[mqttHead].body);sensorData.motion.valid=true;sensorData.motion.timestamp=3001;clockMs=3001;checkMQTTSensorHealth();assert(queued(1)["state"]=="clear");example(TOPIC_ALERT,mqttOutbox[(mqttHead+1)%MQTT_OUTBOX_SIZE].body);
 puts("PASS");
}
'''.replace('SOURCE',str(p/'src/locker_main.cpp'))
if __name__=='__main__':
 import argparse,importlib.util
 parser=argparse.ArgumentParser();parser.add_argument('--update-fixtures',action='store_true');args=parser.parse_args()
 output=run_checks(source,'MQTT shared-v1 production: schema, timed beep/ownership, command boundaries, ACK lifecycle, replay, outbox, status',net=1)
 examples=[]
 spec=importlib.util.spec_from_file_location('mqtt_tool',p/'scripts/mqtt_test.py');tool=importlib.util.module_from_spec(spec);spec.loader.exec_module(tool)
 for line in output.splitlines():
  if line.startswith('EXAMPLE '):
   _,topic,body=line.split(' ',2)
   tool.validate('locker/01/status' if topic=='LWT' else topic,body)
   examples.append({'topic':'locker/01/status' if topic=='LWT' else topic,'payload':json.loads(body)})
 fixtures=p/'test/fixtures/shared_v1_payloads.json'
 if args.update_fixtures:
  fixtures.parent.mkdir(parents=True,exist_ok=True);fixtures.write_text(json.dumps(examples,indent=2)+'\n')
 assert fixtures.exists(),'Generate production fixtures: python3 test/verify_mqtt.py --update-fixtures'
 assert json.loads(fixtures.read_text())==examples,'Production golden payload changed; review contract before updating fixtures'
 print(f'Golden production payloads: {len(examples)} fixtures match shared validator and checked-in JSON: PASS')
 orientation=r'''
 #include "SOURCE"
 int main(){initActuators();initSensors();initAlertManager(reportLocalAlert);initMQTT();wifiStatus=WL_CONNECTED;mqttUp=true;
 alertManager.orientation.active=true;mqttStatus();JsonDocument d;deserializeJson(d,published.back());assert(d["orientation_alert"].as<bool>());}
 '''.replace('SOURCE',str(p/'src/locker_main.cpp'))
 run_checks(orientation,'Enabled orientation latch -> full status',net=1,extra_flags=('-DENABLE_ORIENTATION_ALERTS=1',))
