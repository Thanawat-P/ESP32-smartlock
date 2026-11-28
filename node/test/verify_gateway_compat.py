#!/usr/bin/env python3
"""One focused compatibility smoke: production firmware with mock GPIO/network/clock."""
from verify_nonblocking import run_checks, p

source = r'''
#include "SOURCE"
void command(const char* body){char topic[]="locker/01/command";mqttCallback(topic,(byte*)body,strlen(body));}
unsigned queuedAcks(){unsigned n=0;for(unsigned i=0;i<mqttCount;++i)if(!strcmp(mqttOutbox[(mqttHead+i)%MQTT_OUTBOX_SIZE].topic,TOPIC_ACK))++n;return n;}
unsigned sentAcks(){unsigned n=0;for(auto& topic:publishedTopics)if(topic==TOPIC_ACK)++n;return n;}
unsigned activations(){unsigned n=0;for(auto& e:events)if(e.type=="write"&&e.pin==SOLENOID_PIN&&e.value==SOLENOID_ACTIVE_LEVEL)++n;return n;}
int relayLevel(){for(size_t i=events.size();i>0;--i)if(events[i-1].type=="write"&&events[i-1].pin==SOLENOID_PIN)return events[i-1].value;assert(false);return -1;}
JsonDocument lastAck(){for(size_t i=published.size();i>0;--i)if(publishedTopics[i-1]==TOPIC_ACK){JsonDocument d;assert(!deserializeJson(d,published[i-1]));assert(!retainedFlags[i-1]);return d;}assert(false);return JsonDocument();}
void expectAck(const char* id,bool success,const char* state){
 mqttLoop();auto d=lastAck();assert(d["command_id"]==id&&d["success"].is<bool>()&&d["success"].as<bool>()==success);
 assert(d["lock_state"]==state&&d["physical_confirmed"].is<bool>()&&!d["physical_confirmed"].as<bool>());
 if(!strcmp(state,"lock_commanded"))assert(d["action"]=="lock");
 if(!strcmp(state,"unlock_commanded"))assert(d["action"]=="unlock");
 assert(d["status"].isNull()); // No intermediate shared-v1 ACK can reach the old handler.
}
int main(){
 initActuators();initSensors();initAlertManager(reportLocalAlert);initMQTT();
 assert(relayLevel()==LOW);
 wifiStatus=WL_CONNECTED;brokerUp=true;mqttUp=false;connectMQTT();
 assert(mqttUp&&mqttLegacyConnected&&!willRetained);
 assert(published.size()==2&&publishedTopics[0]==TOPIC_STATUS&&published[0].empty()&&retainedFlags[0]);
 JsonDocument online;deserializeJson(online,published.back());assert(online["contract_revision"]=="gateway-legacy"&&!retainedFlags.back());
 // Exact Gateway envelope: no session or TTL. Output/ACK occur only at the proper stage.
 command("{\"command_id\":\"lock1\",\"action\":\"lock\"}");
 assert(solenoidPending&&!solenoidActive&&queuedAcks()==0);
 updateActuators();serviceMQTTActuatorEvents();assert(solenoidActive&&relayLevel()==HIGH&&queuedAcks()==1);
 assert(unlockRequestSequence==0); // Locking is not authorized retrieval.
 auto began=solenoidStartedAt;auto writes=activations();
 command("{\"command_id\":\"lock1\",\"action\":\"lock\"}");
 assert(solenoidStartedAt==began&&activations()==writes&&queuedAcks()==1);
 expectAck("lock1",true,"lock_commanded");
 clockMs=began+1500;updateActuators();int netBefore=networkCalls;mqttLoop();
 assert(solenoidActive&&!timedActuatorBusy()&&networkCalls>netBefore);
 int samplesBefore=motionReads;for(unsigned i=0;i<20;++i){loop();clockMs+=20;}
 assert(solenoidActive&&motionReads-samplesBefore>=19);

 command("{\"command_id\":\"rest\",\"action\":\"lock\"}");expectAck("rest",false,"unknown");
 assert(lastAck()["error"]=="busy_or_cooldown"&&!solenoidPending);
 incoming="{\"command_id\":\"unlock1\",\"action\":\"unlock\"}";mqttLoop();expectAck("unlock1",true,"unlock_commanded");
 assert(!solenoidActive&&!solenoidPending&&relayLevel()==LOW&&unlockRequestSequence==1);
 command("{\"command_id\":\"unlock-again\",\"action\":\"unlock\"}");expectAck("unlock-again",true,"unlock_commanded");
 assert(relayLevel()==LOW); // Unlock works immediately, including during cooldown.
 command("{\"command_id\":\"cooldown-lock\",\"action\":\"lock\"}");expectAck("cooldown-lock",false,"unknown");
 assert(!solenoidActive&&!solenoidPending&&relayLevel()==LOW);
 // Missing buzzer state is a device-timed 250 ms beep, never continuous ON.
 command("{\"command_id\":\"b1\",\"action\":\"buzzer\"}");assert(buzzerPending&&queuedAcks()==0);
 updateActuators();serviceMQTTActuatorEvents();began=buzzerStartedAt;
 assert(buzzerOwner==BuzzerOwner::RemotePulse&&buzzerDurationMs==250&&queuedAcks()==0);
 clockMs=began+249;updateActuators();assert(buzzerToneOn&&queuedAcks()==0);
 clockMs=began+250;updateActuators();serviceMQTTActuatorEvents();assert(!buzzerToneOn&&!buzzerTimed&&queuedAcks()==1);
 expectAck("b1",true,"unknown");
 // Malformed/shared envelopes cannot fall through into the legacy actuator path.
 const char* invalid[]={"not-json","[]","{\"command_id\":9,\"action\":\"lock\"}",
  "{\"command_id\":\"bad-action\",\"action\":\"unsupported\"}",
  "{\"command_id\":\"bad-state\",\"action\":\"buzzer\",\"state\":null}",
  "{\"command_id\":\"shared-partial\",\"action\":\"lock\",\"session\":null}",
  "{\"command_id\":\"shared-full\",\"action\":\"lock\",\"session\":\"old\",\"issued_at_ms\":0,\"ttl_ms\":5000}",
  "{\"command_id\":\"shared-duration\",\"action\":\"buzzer\",\"duration_ms\":250}"};
 writes=activations();
 for(auto body:invalid){command(body);assert(!solenoidPending&&!buzzerPending&&queuedAcks()==1);mqttLoop();auto d=lastAck();assert(!d["success"].as<bool>()&&d["lock_state"]=="unknown"&&d["error"].is<const char*>());}
 assert(activations()==writes);
 beginTamperSound();command("{\"command_id\":\"alarm-busy\",\"action\":\"buzzer\"}");
 assert(buzzerOwner==BuzzerOwner::TamperContinuous&&buzzerToneOn);expectAck("alarm-busy",false,"unknown");endTamperSound();
 // Same-boot recent IDs survive a reconnect, even after the solenoid cooldown elapsed.
 auto count=sentAcks();std::string boot=mqttBoot;clockMs=7500;mqttUp=false;mqttLoop();
 assert(mqttUp&&boot==mqttBoot&&sentAcks()==count&&!willRetained);
 command("{\"command_id\":\"lock1\",\"action\":\"lock\"}");assert(!solenoidPending&&queuedAcks()==0&&activations()==writes);
 // A completed-but-unsent result is discarded on loss, not replayed to the next connection.
 command("{\"command_id\":\"lock2\",\"action\":\"lock\"}");updateActuators();serviceMQTTActuatorEvents();
 clockMs+=500;updateActuators();serviceMQTTActuatorEvents();assert(queuedAcks()==1);
 mqttUp=false;mqttLoop();assert(queuedAcks()==0&&sentAcks()==count);
 assert(!solenoidActive&&!solenoidPending&&!solenoidRemoteHold);
 clockMs=14000;mqttLoop();assert(mqttUp&&sentAcks()==count);
 writes=activations();command("{\"command_id\":\"lock2\",\"action\":\"lock\"}");assert(!solenoidPending&&queuedAcks()==0&&activations()==writes);
 // Cancel a queued lock before GPIO activation: never send premature success.
 command("{\"command_id\":\"lock3\",\"action\":\"lock\"}");
 clockMs+=100;stopActuators();serviceMQTTActuatorEvents();assert(queuedAcks()==0&&sentAcks()==count);
 // Serial s holds locally; repeated s cannot queue another operation, x clears it.
 clockMs=22000;Serial.input="s\n";handleTestCommands();updateActuators();
 assert(solenoidActive&&!solenoidRemoteHold);writes=activations();
 Serial.input="s\n";handleTestCommands();clockMs+=1500;updateActuators();
 assert(solenoidActive&&activations()==writes);
 auto unlocks=unlockRequestSequence;Serial.input="x\n";handleTestCommands();
 assert(!solenoidActive&&!solenoidPending&&relayLevel()==LOW&&unlockRequestSequence==unlocks+1);
 // Remote holds turn off on observed Wi-Fi loss and never restore on reconnect.
 clockMs+=5000;command("{\"command_id\":\"wifi-loss\",\"action\":\"lock\"}");
 updateActuators();serviceMQTTActuatorEvents();assert(solenoidActive&&solenoidRemoteHold);
 wifiStatus=0;mqttLoop();assert(!solenoidActive&&!solenoidPending&&relayLevel()==LOW&&queuedAcks()==0);
 writes=activations();wifiStatus=WL_CONNECTED;clockMs+=5000;mqttLoop();
 assert(mqttUp&&!solenoidActive&&activations()==writes);
 initActuators();assert(!solenoidActive&&!solenoidPending&&!solenoidRemoteHold);
 AlertEvent alert{AlertType::Tamper,true,3,3,uint32_t(millis())};queueMQTTAlert(alert);auto history=mqttCount;
 alert.active=false;queueMQTTAlert(alert);assert(mqttCount==history); // Old Gateway has no clear lifecycle.
 for(size_t i=0;i<published.size();++i)if(publishedTopics[i]==TOPIC_STATUS&&!published[i].empty()){
  JsonDocument d;assert(!deserializeJson(d,published[i]));assert(d["status"]=="online"&&!retainedFlags[i]);
 } // ACK only: no second completion from uncorrelated legacy commanded status.
 puts("PASS");
}
'''.replace('SOURCE', str(p/'src/locker_main.cpp'))

if __name__ == '__main__':
    run_checks(source, 'Gateway compatibility focused smoke', net=1,
               extra_flags=('-DMQTT_LEGACY_COMPAT=1','-DSOLENOID_HOLD_MODE=1'))
