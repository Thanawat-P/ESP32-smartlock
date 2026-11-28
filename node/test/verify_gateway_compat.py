#!/usr/bin/env python3
"""One focused compatibility smoke: production firmware with mock GPIO/network/clock."""
from verify_nonblocking import run_checks, p

source = r'''
#include "SOURCE"
void command(const char* body){char topic[]="locker/01/command";mqttCallback(topic,(byte*)body,strlen(body));}
unsigned queuedAcks(){unsigned n=0;for(unsigned i=0;i<mqttCount;++i)if(!strcmp(mqttOutbox[(mqttHead+i)%MQTT_OUTBOX_SIZE].topic,TOPIC_ACK))++n;return n;}
unsigned sentAcks(){unsigned n=0;for(auto& topic:publishedTopics)if(topic==TOPIC_ACK)++n;return n;}
unsigned activations(){unsigned n=0;for(auto& e:events)if(e.type=="write"&&e.pin==SOLENOID_PIN&&e.value==SOLENOID_ACTIVE_LEVEL)++n;return n;}
JsonDocument lastAck(){for(size_t i=published.size();i>0;--i)if(publishedTopics[i-1]==TOPIC_ACK){JsonDocument d;assert(!deserializeJson(d,published[i-1]));assert(!retainedFlags[i-1]);return d;}assert(false);return JsonDocument();}
void expectAck(const char* id,bool success,const char* state){
 mqttLoop();auto d=lastAck();assert(d["command_id"]==id&&d["success"].is<bool>()&&d["success"].as<bool>()==success);
 assert(d["lock_state"]==state&&d["physical_confirmed"].is<bool>()&&!d["physical_confirmed"].as<bool>());
 assert(d["status"].isNull()); // No intermediate shared-v1 ACK can reach the old handler.
}
int main(){
 initActuators();initSensors();initAlertManager(reportLocalAlert);initMQTT();
 wifiStatus=WL_CONNECTED;brokerUp=true;mqttUp=false;connectMQTT();
 assert(mqttUp&&mqttLegacyConnected&&!willRetained);
 assert(published.size()==2&&publishedTopics[0]==TOPIC_STATUS&&published[0].empty()&&retainedFlags[0]);
 JsonDocument online;deserializeJson(online,published.back());assert(online["contract_revision"]=="gateway-legacy"&&!retainedFlags.back());
 // Exact Gateway envelope: no session or TTL. Output/ACK occur only at the proper stage.
 command("{\"command_id\":\"u1\",\"action\":\"unlock\"}");
 assert(solenoidPending&&!solenoidActive&&queuedAcks()==0);
 updateActuators();serviceMQTTActuatorEvents();assert(solenoidActive&&queuedAcks()==0);
 auto began=solenoidStartedAt;auto writes=activations();
 command("{\"command_id\":\"u1\",\"action\":\"unlock\"}");
 assert(solenoidStartedAt==began&&activations()==writes&&queuedAcks()==0);
 clockMs=began+499;updateActuators();int netBefore=networkCalls;mqttLoop();assert(solenoidActive&&networkCalls==netBefore);
 clockMs=began+500;updateActuators();serviceMQTTActuatorEvents();assert(!solenoidActive&&queuedAcks()==1);
 expectAck("u1",true,"unlock_commanded");
 command("{\"command_id\":\"rest\",\"action\":\"unlock\"}");expectAck("rest",false,"unknown");
 assert(lastAck()["error"]=="busy_or_cooldown"&&!solenoidPending);
 command("{\"command_id\":\"l1\",\"action\":\"lock\"}");expectAck("l1",true,"lock_commanded");
 // Missing buzzer state is a device-timed 250 ms beep, never continuous ON.
 command("{\"command_id\":\"b1\",\"action\":\"buzzer\"}");assert(buzzerPending&&queuedAcks()==0);
 updateActuators();serviceMQTTActuatorEvents();began=buzzerStartedAt;
 assert(buzzerOwner==BuzzerOwner::RemotePulse&&buzzerDurationMs==250&&queuedAcks()==0);
 clockMs=began+249;updateActuators();assert(buzzerToneOn&&queuedAcks()==0);
 clockMs=began+250;updateActuators();serviceMQTTActuatorEvents();assert(!buzzerToneOn&&!buzzerTimed&&queuedAcks()==1);
 expectAck("b1",true,"unknown");
 // Malformed/shared envelopes cannot fall through into the legacy actuator path.
 const char* invalid[]={"not-json","[]","{\"command_id\":9,\"action\":\"unlock\"}",
  "{\"command_id\":\"bad-action\",\"action\":\"unsupported\"}",
  "{\"command_id\":\"bad-state\",\"action\":\"buzzer\",\"state\":null}",
  "{\"command_id\":\"shared-partial\",\"action\":\"unlock\",\"session\":null}",
  "{\"command_id\":\"shared-full\",\"action\":\"unlock\",\"session\":\"old\",\"issued_at_ms\":0,\"ttl_ms\":5000}",
  "{\"command_id\":\"shared-duration\",\"action\":\"buzzer\",\"duration_ms\":250}"};
 writes=activations();
 for(auto body:invalid){command(body);assert(!solenoidPending&&!buzzerPending&&queuedAcks()==1);mqttLoop();auto d=lastAck();assert(!d["success"].as<bool>()&&d["lock_state"]=="unknown"&&d["error"].is<const char*>());}
 assert(activations()==writes);
 beginTamperSound();command("{\"command_id\":\"alarm-busy\",\"action\":\"buzzer\"}");
 assert(buzzerOwner==BuzzerOwner::TamperContinuous&&buzzerToneOn);expectAck("alarm-busy",false,"unknown");endTamperSound();
 // Same-boot recent IDs survive a reconnect, even after the solenoid cooldown elapsed.
 auto count=sentAcks();std::string boot=mqttBoot;clockMs=7500;mqttUp=false;mqttLoop();
 assert(mqttUp&&boot==mqttBoot&&sentAcks()==count&&!willRetained);
 command("{\"command_id\":\"u1\",\"action\":\"unlock\"}");assert(!solenoidPending&&queuedAcks()==0&&activations()==writes);
 // A completed-but-unsent result is discarded on loss, not replayed to the next connection.
 command("{\"command_id\":\"u2\",\"action\":\"unlock\"}");updateActuators();serviceMQTTActuatorEvents();
 clockMs+=500;updateActuators();serviceMQTTActuatorEvents();assert(queuedAcks()==1);
 mqttUp=false;mqttLoop();assert(queuedAcks()==0&&sentAcks()==count);
 clockMs=14000;mqttLoop();assert(mqttUp&&sentAcks()==count);
 writes=activations();command("{\"command_id\":\"u2\",\"action\":\"unlock\"}");assert(!solenoidPending&&queuedAcks()==0&&activations()==writes);
 // Early cancellation is an uncertain outcome: no success:false that could imply no motion.
 command("{\"command_id\":\"u3\",\"action\":\"unlock\"}");updateActuators();serviceMQTTActuatorEvents();
 clockMs+=100;stopActuators();serviceMQTTActuatorEvents();assert(queuedAcks()==0&&sentAcks()==count);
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
               extra_flags=('-DMQTT_LEGACY_COMPAT=1',))
