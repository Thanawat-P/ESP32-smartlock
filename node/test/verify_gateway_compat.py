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
 assert(!solenoidPending&&!solenoidActive&&relayLevel()==LOW&&queuedAcks()==1);
 assert(unlockRequestSequence==0); // Locking is not authorized retrieval.
 expectAck("lock1",true,"lock_commanded");
 incoming="{\"command_id\":\"unlock1\",\"action\":\"unlock\"}";mqttLoop();
 assert(solenoidPending&&!solenoidActive&&queuedAcks()==0);
 updateActuators();serviceMQTTActuatorEvents();
 assert(solenoidActive&&relayLevel()==HIGH&&queuedAcks()==(SOLENOID_HOLD_MODE?1:0)&&unlockRequestSequence==1);
 auto began=solenoidStartedAt;auto writes=activations();
#if SOLENOID_HOLD_MODE
 expectAck("unlock1",true,"unlock_commanded");
 assert(lastAck()["timestamp"].as<uint32_t>()==began&&relayLevel()==HIGH);
#endif
 int netBefore=networkCalls,samplesBefore=motionReads;
 for(unsigned i=0;i<20;++i){clockMs=began+i*20;loop();}
 command("{\"command_id\":\"unlock1\",\"action\":\"unlock\"}");
 assert(solenoidStartedAt==began&&activations()==writes&&queuedAcks()==0);
 clockMs=began+499;updateActuators();mqttLoop();
 assert(solenoidActive&&motionReads-samplesBefore>=19&&queuedAcks()==0);
#if SOLENOID_HOLD_MODE
 assert(networkCalls>netBefore);
 clockMs=began+60000;updateActuators();
 assert(relayLevel()==HIGH);
 incoming="{\"command_id\":\"lock-early\",\"action\":\"lock\"}";
 expectAck("lock-early",true,"lock_commanded");
 assert(!solenoidActive&&relayLevel()==LOW);
#else
 assert(networkCalls==netBefore);
 clockMs=began+500;updateActuators();serviceMQTTActuatorEvents();
 assert(!solenoidActive&&relayLevel()==LOW&&queuedAcks()==1);
 expectAck("unlock1",true,"unlock_commanded");
 assert(lastAck()["timestamp"].as<uint32_t>()==began+500);
#endif
 clockMs=solenoidStoppedAt+4999;
 command("{\"command_id\":\"cooldown-unlock\",\"action\":\"unlock\"}");
 expectAck("cooldown-unlock",false,"unknown");
 assert(lastAck()["error"]=="busy_or_cooldown");
 command("{\"command_id\":\"lock2\",\"action\":\"lock\"}");expectAck("lock2",true,"lock_commanded");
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
 auto count=sentAcks();std::string boot=mqttBoot;clockMs+=MQTT_RETRY_MS;mqttUp=false;mqttLoop();
 assert(mqttUp&&boot==mqttBoot&&sentAcks()==count&&!willRetained);
 command("{\"command_id\":\"unlock1\",\"action\":\"unlock\"}");assert(!solenoidPending&&queuedAcks()==0&&activations()==writes);
 // A completed-but-unsent result is discarded on loss, not replayed to the next connection.
 command("{\"command_id\":\"unlock2\",\"action\":\"unlock\"}");updateActuators();serviceMQTTActuatorEvents();
#if SOLENOID_HOLD_MODE
 assert(queuedAcks()==1&&relayLevel()==HIGH);
#else
 clockMs+=500;updateActuators();serviceMQTTActuatorEvents();assert(queuedAcks()==1);
#endif
 mqttUp=false;mqttLoop();assert(queuedAcks()==0&&sentAcks()==count);
 assert(!solenoidActive&&!solenoidPending&&relayLevel()==LOW);
 clockMs+=MQTT_RETRY_MS;mqttLoop();assert(mqttUp&&sentAcks()==count);
 writes=activations();command("{\"command_id\":\"unlock2\",\"action\":\"unlock\"}");assert(!solenoidPending&&queuedAcks()==0&&activations()==writes);
 // Lock cancels a queued unlock. Legacy mode emits only the lock completion.
 clockMs+=5000;command("{\"command_id\":\"unlock3\",\"action\":\"unlock\"}");assert(solenoidPending);
 command("{\"command_id\":\"lock3\",\"action\":\"lock\"}");updateActuators();
 assert(!solenoidPending&&relayLevel()==LOW&&activations()==writes&&queuedAcks()==1);
 expectAck("lock3",true,"lock_commanded");assert(sentAcks()==count+1);
 // Serial s starts a pulse; repeated s cannot extend it and x clears it early.
 clockMs+=2000;Serial.input="s\n";handleTestCommands();updateActuators();
 assert(solenoidActive&&relayLevel()==HIGH);writes=activations();began=solenoidStartedAt;
 clockMs=began+100;Serial.input="s\n";handleTestCommands();
 assert(solenoidActive&&activations()==writes&&solenoidStartedAt==began);
 auto unlocks=unlockRequestSequence;Serial.input="x\n";handleTestCommands();
 assert(!solenoidActive&&!solenoidPending&&relayLevel()==LOW&&unlockRequestSequence==unlocks);
 // A remote pulse expires on its own if Wi-Fi drops while HIGH.
 clockMs+=5000;command("{\"command_id\":\"wifi-loss\",\"action\":\"unlock\"}");
 updateActuators();serviceMQTTActuatorEvents();assert(solenoidActive);began=solenoidStartedAt;
 count=sentAcks();wifiStatus=0;clockMs=began+499;mqttLoop();
#if SOLENOID_HOLD_MODE
 assert(relayLevel()==LOW);
#else
 assert(relayLevel()==HIGH);
#endif
 clockMs=began+500;loop();
 assert(!solenoidActive&&!solenoidPending&&relayLevel()==LOW&&queuedAcks()==0&&sentAcks()==count);
 writes=activations();wifiStatus=WL_CONNECTED;clockMs+=5000;mqttLoop();
 assert(mqttUp&&!solenoidActive&&activations()==writes);
#if SOLENOID_HOLD_MODE
 Serial.input="s\n";handleTestCommands();updateActuators();
 assert(solenoidActive&&relayLevel()==HIGH);
 // An observed MQTT disconnect also cancels a hold started by Serial.
 mqttUp=false;brokerUp=false;mqttLoop();
 assert(!solenoidActive&&relayLevel()==LOW);
#endif
 initActuators();assert(!solenoidActive&&!solenoidPending&&relayLevel()==LOW);
 AlertEvent alert{AlertType::Tamper,true,3,3,uint32_t(millis())};queueMQTTAlert(alert);auto history=mqttCount;
 alert.active=false;queueMQTTAlert(alert);assert(mqttCount==history); // Old Gateway has no clear lifecycle.
 for(size_t i=0;i<published.size();++i)if(publishedTopics[i]==TOPIC_STATUS&&!published[i].empty()){
  JsonDocument d;assert(!deserializeJson(d,published[i]));assert(d["status"]=="online"&&!retainedFlags[i]);
 } // ACK only: no second completion from uncorrelated legacy commanded status.
 puts("PASS");
}
'''.replace('SOURCE', str(p/'src/locker_main.cpp'))

if __name__ == '__main__':
    for mode in (0, 1):
        run_checks(source, f'Gateway compatibility smoke (hold={mode})', net=1,
                   extra_flags=('-DMQTT_LEGACY_COMPAT=1', f'-DSOLENOID_HOLD_MODE={mode}'))
