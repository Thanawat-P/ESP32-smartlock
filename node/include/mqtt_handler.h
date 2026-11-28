#ifndef MQTT_HANDLER_H
#define MQTT_HANDLER_H
#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <esp_system.h>
#include "config.h"
#include "actuators.h"
#include "sensors.h"
#include "alert_manager.h"

inline WiFiClient wifiClient;
inline PubSubClient mqttClient(wifiClient);
inline char mqttBoot[17]{}, mqttSession[17]{}, mqttNetworkId[96]{};
inline uint32_t mqttEventSequence=0, mqttPublishFailures=0, mqttDropped=0;
inline bool mqttConfigured=false, mqttStatusDue=true;
inline uint32_t mqttLastStatus=0;
struct MQTTMessage { char topic[40]{}; char body[768]{}; };
inline MQTTMessage mqttOutbox[MQTT_OUTBOX_SIZE];
inline unsigned mqttHead=0,mqttCount=0;
inline void mqttNonce(char* target) {
    snprintf(target,17,"%08lx%08lx",static_cast<unsigned long>(esp_random()),static_cast<unsigned long>(esp_random()));
}
inline void mqttMetadata(JsonDocument& doc) {
    doc["schema_version"]=1;doc["device_id"]=MQTT_CLIENT_ID;doc["locker_id"]=LOCKER_ID;
    doc["boot_id"]=mqttBoot;doc["timestamp"]=millis();
}
inline bool mqttSerialize(JsonDocument& doc,char* buffer,size_t capacity) {
    if(measureJson(doc)>=capacity){++mqttDropped;return false;}
    serializeJson(doc,buffer,capacity);return true;
}
inline bool mqttQueue(const char* topic,JsonDocument& doc) {
    char body[768];if(!mqttSerialize(doc,body,sizeof body))return false;
    if(mqttCount==MQTT_OUTBOX_SIZE){mqttHead=(mqttHead+1)%MQTT_OUTBOX_SIZE;--mqttCount;++mqttDropped;}
    auto& entry=mqttOutbox[(mqttHead+mqttCount)%MQTT_OUTBOX_SIZE];
    snprintf(entry.topic,sizeof entry.topic,"%s",topic);snprintf(entry.body,sizeof entry.body,"%s",body);++mqttCount;return true;
}
inline bool publishJSON(const char* topic,JsonDocument& doc,bool retain=false) {
    if(timedActuatorBusy()||!mqttClient.connected())return false;
    char buffer[768];if(!mqttSerialize(doc,buffer,sizeof buffer))return false;
    if(!mqttClient.publish(topic,buffer,retain)){++mqttPublishFailures;return false;}return true;
}
inline void publishWeight(float value) {
    if(!isfinite(value))return;
    char number[32];snprintf(number,sizeof number,"%.9g",double(value));
    JsonDocument doc;doc["device_id"]=MQTT_CLIENT_ID;doc["weight_kg"]=serialized(number);doc["timestamp"]=millis();publishJSON(TOPIC_WEIGHT,doc);
}
inline void publishTemperature(float value) {
    if(!validTemperature(value))return;
    JsonDocument doc;doc["device_id"]=MQTT_CLIENT_ID;doc["temperature_c"]=value;doc["timestamp"]=millis();publishJSON(TOPIC_TEMPERATURE,doc);
}
inline void publishMotion(MotionData m) {
    if(!validMotion(m))return;
    JsonDocument doc;doc["device_id"]=MQTT_CLIENT_ID;
    doc["ax"]=m.ax;doc["ay"]=m.ay;doc["az"]=m.az;doc["magnitude"]=m.magnitude;doc["vibration_score"]=m.vibration;doc["timestamp"]=millis();
    // Additive diagnostics; original mandatory fields/units remain unchanged.
    doc["gx"]=m.gx;doc["gy"]=m.gy;doc["gz"]=m.gz;
    if(alertManager.gravityReady)doc["dynamic_accel"]=alertManager.dynamicMagnitude;else doc["dynamic_accel"]=nullptr;
    doc["gyro_magnitude"]=vectorMagnitude(m.gx,m.gy,m.gz);
    doc["abnormal_windows"]=alertManager.abnormalWindows;doc["baseline_ready"]=alertManager.baselineReady;
    doc["tamper_state"]=alertManager.tamperState==TamperState::Normal?"NORMAL":(alertManager.tamperState==TamperState::Active?"ACTIVE":"RECOVERY");
    publishJSON(TOPIC_MOTION,doc);
}
inline void queueMQTTAlert(const AlertEvent& event) {
    JsonDocument doc;mqttMetadata(doc);doc["event_id"]=++mqttEventSequence;
    doc["event"]=alertName(event.type);doc["state"]=event.active?"active":"clear";
    doc["value"]=event.value;doc["threshold"]=event.threshold;doc["unit"]=alertUnit(event.type);doc["timestamp"]=event.timestamp;
    if(event.type==AlertType::Tamper){doc["accel_peak"]=event.motion.accelPeak;doc["gyro_peak"]=event.motion.gyroPeak;}
    mqttQueue(TOPIC_ALERT,doc);mqttStatusDue=true;
}
inline void mqttAck(const char* id,const char* action,const char* status,const char* reason) {
    JsonDocument doc;mqttMetadata(doc);doc["command_id"]=id;doc["action"]=action;doc["status"]=status;doc["reason"]=reason;
    doc["physical_confirmed"]=false;mqttQueue(TOPIC_ACK,doc);
}
struct MQTTCommandSeen { char id[49]{};uint32_t issued=0,ttl=0;bool used=false; };
inline MQTTCommandSeen mqttSeen[MQTT_COMMAND_CACHE_SIZE];
inline char mqttPulseId[49]{};
inline bool mqttPulseTracked=false,mqttPulseStarted=false;
inline uint32_t mqttPulseStart=0;
inline void serviceMQTTActuatorEvents() {
    if(!mqttPulseTracked)return;
    if(solenoidActive&&!mqttPulseStarted){mqttPulseStarted=true;mqttPulseStart=solenoidStartedAt;mqttAck(mqttPulseId,"unlock","started","relay_active");}
    if(!solenoidActive&&!solenoidPending){
        bool complete=mqttPulseStarted&&uint32_t(millis()-mqttPulseStart)>=SOLENOID_PULSE_MS;
        mqttAck(mqttPulseId,"unlock",complete?"completed":"cancelled",complete?"pulse_finished":"stopped_before_deadline");
        mqttPulseTracked=false;
    }
}
inline bool mqttValidId(const char* id) {
    if(!id||!*id||strlen(id)>48)return false;
    for(const char* p=id;*p;++p)if(!((*p>='a'&&*p<='z')||(*p>='A'&&*p<='Z')||(*p>='0'&&*p<='9')||*p=='-'||*p=='_'))return false;
    return true;
}
inline void mqttCallback(char* topic,byte* payload,unsigned length) {
    if(strcmp(topic,TOPIC_COMMAND))return;
    JsonDocument doc;
    if(length>768||deserializeJson(doc,payload,length)||!doc.is<JsonObject>()){mqttAck("","","rejected","invalid_json");return;}
    const char* id=doc["command_id"].is<const char*>()?doc["command_id"].as<const char*>():"";
    const char* action=doc["action"].is<const char*>()?doc["action"].as<const char*>():"";
    if(!mqttValidId(id)){mqttAck("",action,"rejected","invalid_command_id");return;}
    if(!doc["session"].is<const char*>()||!mqttSession[0]||strcmp(doc["session"].as<const char*>(),mqttSession)){mqttAck(id,action,"rejected","wrong_session");return;}
    if(!doc["issued_at_ms"].is<uint32_t>()||!doc["ttl_ms"].is<uint32_t>()){mqttAck(id,action,"rejected","invalid_expiry");return;}
    uint32_t issued=doc["issued_at_ms"],ttl=doc["ttl_ms"];
    if(!ttl||ttl>MQTT_COMMAND_TTL_MAX_MS||uint32_t(millis()-issued)>ttl){mqttAck(id,action,"rejected","expired_or_future");return;}
    int freeSlot=-1;
    for(unsigned i=0;i<MQTT_COMMAND_CACHE_SIZE;++i){
        auto& entry=mqttSeen[i];if(entry.used&&uint32_t(millis()-entry.issued)>entry.ttl)entry.used=false;
        if(entry.used&&!strcmp(entry.id,id)){mqttAck(id,action,"rejected","duplicate");return;}
        if(!entry.used)freeSlot=i;
    }
    if(freeSlot<0){mqttAck(id,action,"rejected","dedup_capacity");return;}
    auto& seen=mqttSeen[freeSlot];seen.used=true;seen.issued=issued;seen.ttl=ttl;snprintf(seen.id,sizeof seen.id,"%s",id);
    bool unlock=!strcmp(action,"unlock"),lock=!strcmp(action,"lock"),buzzer=!strcmp(action,"buzzer");
    const char* state=doc["state"].is<const char*>()?doc["state"].as<const char*>():"";
    if(!unlock&&!lock&&!buzzer){mqttAck(id,action,"rejected","unknown_action");return;}
    if(buzzer&&strcmp(state,"on")&&strcmp(state,"off")){mqttAck(id,action,"rejected","invalid_buzzer_state");return;}
    if((unlock||lock)&&!ENABLE_ACTUATORS){mqttAck(id,action,"rejected","solenoid_disabled");return;}
    if(buzzer&&!ENABLE_BUZZER){mqttAck(id,action,"rejected","buzzer_disabled");return;}
    if(unlock){
        if(!unlockLocker()){mqttAck(id,action,"rejected","busy_or_cooldown");return;}
        snprintf(mqttPulseId,sizeof mqttPulseId,"%s",id);mqttPulseTracked=true;mqttPulseStarted=false;
    }else if(lock){lockLocker();serviceMQTTActuatorEvents();}
    else if(!strcmp(state,"on"))buzzerOn();else buzzerOff();
    mqttAck(id,action,"accepted",unlock?"queued":"output_commanded");
    if(!unlock)mqttAck(id,action,"completed","output_commanded");
    if(unlock||lock){JsonDocument status;status["status"]=unlock?"unlock_commanded":"lock_commanded";mqttQueue(TOPIC_STATUS,status);}
}
inline void mqttStatus() {
    JsonDocument doc;mqttMetadata(doc);doc["status"]="online";doc["command_session"]=mqttSession;
    doc["tamper_state"]=alertManager.tamperState==TamperState::Normal?"NORMAL":(alertManager.tamperState==TamperState::Active?"ACTIVE":"RECOVERY");
    doc["temperature_alert"]=alertManager.temperature.active;doc["weight_alert"]=alertManager.weight.active;
    doc["motion_valid"]=readingFresh(sensorData.motion,millis(),MOTION_MAX_AGE_MS);
    doc["weight_valid"]=readingFresh(sensorData.weight,millis(),WEIGHT_MAX_AGE_MS);
    doc["temperature_valid"]=readingFresh(sensorData.temperature,millis(),TEMPERATURE_MAX_AGE_MS);
    doc["outbox_dropped"]=mqttDropped;doc["publish_failures"]=mqttPublishFailures;
    if(publishJSON(TOPIC_STATUS,doc,true)){mqttStatusDue=false;mqttLastStatus=millis();}
}
inline void checkMQTTSensorHealth() {
    static bool started=false,previous[3]={};static uint32_t began=0;
    if(!started){started=true;began=millis();}
    if(uint32_t(millis()-began)<3000)return;
    bool current[]={readingFresh(sensorData.motion,millis(),MOTION_MAX_AGE_MS),readingFresh(sensorData.weight,millis(),WEIGHT_MAX_AGE_MS),readingFresh(sensorData.temperature,millis(),TEMPERATURE_MAX_AGE_MS)};
    const char* names[]={"mpu6050","hx711","ds18b20"};
    for(unsigned i=0;i<3;++i){
        // First health report is explicit for failed sensors; healthy startup is not an alarm.
        static bool known[3]={};
        if((known[i]&&current[i]!=previous[i])||(!known[i]&&!current[i])){
            JsonDocument doc;mqttMetadata(doc);doc["event_id"]=++mqttEventSequence;doc["event"]="sensor_failure";doc["reason"]="invalid_or_stale";doc["sensor"]=names[i];doc["state"]=current[i]?"clear":"active";mqttQueue(TOPIC_ALERT,doc);mqttStatusDue=true;
        }
        known[i]=true;previous[i]=current[i];
    }
}
inline void initMQTT() {
    mqttNonce(mqttBoot);mqttNonce(mqttSession);
    snprintf(mqttNetworkId,sizeof mqttNetworkId,"%s-%012llX",MQTT_CLIENT_ID,(unsigned long long)ESP.getEfuseMac());
    mqttClient.setServer(MQTT_BROKER,MQTT_PORT);mqttClient.setCallback(mqttCallback);
    mqttConfigured=mqttClient.setBufferSize(MQTT_PACKET_BYTES);
    if(!mqttConfigured)Serial.println("MQTT disabled: packet buffer allocation failed");
    mqttClient.setKeepAlive(MQTT_KEEPALIVE_S);
    wifiClient.setTimeout(MQTT_SOCKET_TIMEOUT_S);mqttClient.setSocketTimeout(MQTT_SOCKET_TIMEOUT_S);
}
inline void connectMQTT() {
    static bool attempted=false;static uint32_t lastAttempt=0;
    if(!mqttConfigured||timedActuatorBusy()||WiFi.status()!=WL_CONNECTED||mqttClient.connected())return;
    if(attempted&&uint32_t(millis()-lastAttempt)<MQTT_RETRY_MS)return;
    attempted=true;
    char will[160];snprintf(will,sizeof will,"{\"status\":\"offline\",\"device_id\":\"%s\",\"boot_id\":\"%s\"}",MQTT_CLIENT_ID,mqttBoot);
    mqttNonce(mqttSession);for(auto& seen:mqttSeen)seen.used=false;
    if(mqttClient.connect(mqttNetworkId,MQTT_USERNAME[0]?MQTT_USERNAME:nullptr,MQTT_PASSWORD[0]?MQTT_PASSWORD:nullptr,TOPIC_STATUS,0,true,will)){
        // A fresh clean session never accepts the preceding connection's commands.
        if(!mqttClient.subscribe(TOPIC_COMMAND)){++mqttPublishFailures;wifiClient.stop();}
        else{mqttStatusDue=true;mqttStatus();Serial.println("MQTT connected; subscription requested");}
    }else Serial.printf("MQTT connection failed: %d\n",mqttClient.state());
    lastAttempt=millis();
}
inline void mqttLoop() {
    if(!mqttConfigured||timedActuatorBusy())return;
    if(WiFi.status()!=WL_CONNECTED){wifiClient.stop();return;}
    if(!mqttClient.connected())connectMQTT();
    if(!mqttClient.connected())return;
    mqttClient.loop(); // May queue a pulse; it starts only after returning to main loop.
    if(timedActuatorBusy())return;
    if(mqttStatusDue||uint32_t(millis()-mqttLastStatus)>=MQTT_STATUS_MS)mqttStatus();
    if(mqttCount){auto& entry=mqttOutbox[mqttHead];if(mqttClient.publish(entry.topic,entry.body,false)){mqttHead=(mqttHead+1)%MQTT_OUTBOX_SIZE;--mqttCount;}else ++mqttPublishFailures;}
}
#endif
