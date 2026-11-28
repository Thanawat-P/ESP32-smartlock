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
void reset(){clockMs=0;initActuators();initSensors();initAlertManager(reportLocalAlert);mqttHead=mqttCount=mqttDropped=mqttPublishFailures=0;mqttPulseTracked=mqttPulseStarted=false;for(auto& e:mqttSeen)e.used=false;published.clear();publishedTopics.clear();retainedFlags.clear();wifiStatus=WL_CONNECTED;mqttUp=true;publishOK=subscribeOK=bufferOK=true;initMQTT();events.clear();}
std::string envelope(const char* id,const char* action,const char* state="",uint32_t issued=UINT32_MAX,uint32_t ttl=5000){JsonDocument d;d["command_id"]=id;d["action"]=action;d["session"]=mqttSession;d["issued_at_ms"]=issued==UINT32_MAX?uint32_t(millis()):issued;d["ttl_ms"]=ttl;if(*state)d["state"]=state;std::string s;serializeJson(d,s);return s;}
void command(std::string s){char topic[]="locker/01/command";mqttCallback(topic,(byte*)s.data(),s.size());}
void example(const char* topic,const char* body){printf("EXAMPLE %s %s\n",topic,body);}
int main(){
 reset();float value=.1234567f;publishWeight(value);auto w=lastPublished();assert(fabsf(w["weight_kg"].as<float>()-value)<.0000001f);assert(!retainedFlags.back());example(TOPIC_WEIGHT,published.back().c_str());
 size_t n=published.size();publishWeight(NAN);publishTemperature(-127);assert(published.size()==n);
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
 command(envelope("lock","lock"));assert(lastAck()["status"]=="completed");
 command(envelope("on","buzzer","on"));assert(buzzerOwner==BuzzerOwner::ManualContinuous);
 command(envelope("off","buzzer","off"));assert(!buzzerToneOn);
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
 reset();std::string old=envelope("retained-old","unlock");mqttUp=false;brokerUp=true;int before=subscriptions;connectMQTT();assert(subscriptions==before+1&&willRetained);assert(willBody.find("offline")!=std::string::npos);example("LWT",willBody.c_str());
 auto status=lastPublished();assert(status["status"]=="online"&&status["command_session"]==mqttSession);assert(retainedFlags.back());example(TOPIC_STATUS,published.back().c_str());
 command(old);assert(lastAck()["reason"]=="wrong_session"&&!solenoidPending);
 // Alert history is bounded, nonretained, and retains occurrence time, not current state.
 reset();mqttUp=false;AlertEvent event{AlertType::Tamper,true,3,3,123};queueMQTTAlert(event);event.active=false;event.timestamp=456;queueMQTTAlert(event);
 assert(queued()["state"]=="active"&&queued(1)["state"]=="clear");example(TOPIC_ALERT,mqttOutbox[mqttHead].body);
 alertManager.tamperState=TamperState::Normal;mqttUp=true;mqttStatus();assert(lastPublished()["tamper_state"]=="NORMAL");
 publishOK=false;unsigned count=mqttCount;mqttLoop();assert(mqttCount==count);publishOK=true;mqttLoop();assert(mqttCount==count-1&&!retainedFlags.back());
 // A network failure during a pulse never enters blocking network I/O.
 reset();command(envelope("network-fail","unlock"));updateActuators();serviceMQTTActuatorEvents();int calls=networkCalls;wifiStatus=0;clockMs=499;mqttLoop();assert(networkCalls==calls&&solenoidActive);clockMs=500;updateActuators();assert(!solenoidActive);
 // Health events represent invalid/stale availability, not a physical diagnosis.
 reset();checkMQTTSensorHealth();clockMs=3000;sensorData.weight.valid=sensorData.temperature.valid=true;sensorData.weight.timestamp=sensorData.temperature.timestamp=clockMs;checkMQTTSensorHealth();assert(queued()["event"]=="sensor_failure");example(TOPIC_ALERT,mqttOutbox[mqttHead].body);sensorData.motion.valid=true;sensorData.motion.timestamp=3001;clockMs=3001;checkMQTTSensorHealth();assert(queued(1)["state"]=="clear");
 puts("PASS");
}
'''.replace('SOURCE',str(p/'src/locker_main.cpp'))
if __name__=='__main__':
 output=run_checks(source,'MQTT production: serialization, secure commands, ACK lifecycle, dedup capacity, replay/reconnect, outbox, failures',net=1)
 examples=[]
 for line in output.splitlines():
  if line.startswith('EXAMPLE '):
   _,topic,body=line.split(' ',2);examples.append({'topic':topic,'payload':json.loads(body)})
 pathlib.Path('/private/tmp/phase3-mqtt-examples.json').write_text(json.dumps(examples,indent=2))
