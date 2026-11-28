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
    if(!validWeight(value))return;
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
    if(MQTT_LEGACY_COMPAT&&!event.active)return; // Old Gateway treats every notification as an alert.
    const char* canonical=nullptr;
    const char* severity="high";
    switch(event.type){
        case AlertType::Tamper: case AlertType::Orientation: canonical="tamper_detected";break;
        case AlertType::Temperature: canonical="temperature_high";break;
        case AlertType::Weight: canonical="weight_anomaly";severity="medium";break;
        default: ++mqttDropped;return; // No implicit mapping of unused detector enum values.
    }
    JsonDocument doc;mqttMetadata(doc);doc["event_id"]=++mqttEventSequence;
    if(!mqttEventSequence)doc["event_id"]=++mqttEventSequence;
    doc["event"]=canonical;doc["source_event"]=alertName(event.type);doc["severity"]=severity;
    doc["state"]=event.active?"active":"clear";
    doc["value"]=event.value;doc["threshold"]=event.threshold;doc["unit"]=alertUnit(event.type);doc["timestamp"]=event.timestamp;
    if(event.type==AlertType::Tamper){doc["accel_peak"]=event.motion.accelPeak;doc["gyro_peak"]=event.motion.gyroPeak;}
    mqttQueue(TOPIC_ALERT,doc);mqttStatusDue=true;
}
inline void mqttAckAt(const char* id,const char* action,const char* status,const char* reason,uint32_t timestamp) {
#if MQTT_LEGACY_COMPAT
    // Cancellation/duplicates do not prove non-execution. Let the Gateway time out.
    const bool complete=!strcmp(status,"completed");
    if(!complete&&(strcmp(status,"rejected")||!strcmp(reason,"duplicate")))return;
    JsonDocument doc;mqttMetadata(doc);doc["command_id"]=id;doc["action"]=action;
    doc["success"]=complete;doc["physical_confirmed"]=false;doc["timestamp"]=timestamp;
    doc["lock_state"]=complete&&!strcmp(action,"unlock")?"unlock_commanded":
                       (complete&&!strcmp(action,"lock")?"lock_commanded":"unknown");
    if(!complete)doc["error"]=reason;
    mqttQueue(TOPIC_ACK,doc);
#else
    JsonDocument doc;mqttMetadata(doc);doc["command_id"]=id;doc["action"]=action;doc["status"]=status;doc["reason"]=reason;
    doc["timestamp"]=timestamp;
    doc["physical_confirmed"]=false;mqttQueue(TOPIC_ACK,doc);
#endif
}
inline void mqttAck(const char* id,const char* action,const char* status,const char* reason) {
    mqttAckAt(id,action,status,reason,millis());
}
struct MQTTCommandSeen { char id[49]{};uint32_t issued=0,ttl=0;bool used=false; };
inline MQTTCommandSeen mqttSeen[MQTT_COMMAND_CACHE_SIZE];
inline char mqttPulseId[49]{};
inline bool mqttPulseTracked=false,mqttPulseStarted=false;
inline uint32_t mqttPulseStart=0;
inline char mqttBeepId[49]{};
inline bool mqttBeepTracked=false,mqttBeepStarted=false;
#if MQTT_LEGACY_COMPAT
inline unsigned mqttLegacyNextSlot=0;
inline bool mqttLegacyConnected=false,mqttLegacyStatusCleared=false;
inline void mqttLegacyDisconnect() {
    // A remotely commanded hold ends when this connection is observed lost.
    // LOW also unlocks this installation: network-loss behavior is fail-open.
    // Local Serial holds remain under local x / remote unlock control.
    if(solenoidRemoteHold)stopSolenoid();
    // Keep recent command IDs across reconnects, but never replay their results.
    unsigned kept=0;
    for(unsigned i=0;i<mqttCount;++i){
        auto& entry=mqttOutbox[(mqttHead+i)%MQTT_OUTBOX_SIZE];
        if(strcmp(entry.topic,TOPIC_ACK))mqttOutbox[(mqttHead+kept++)%MQTT_OUTBOX_SIZE]=entry;
        else ++mqttDropped;
    }
    mqttCount=kept;
    mqttPulseTracked=mqttBeepTracked=false;
    mqttLegacyConnected=mqttLegacyStatusCleared=false;
}
#endif
inline void serviceMQTTActuatorEvents() {
    if(mqttPulseTracked){
        const char* action=SOLENOID_HOLD_MODE?"lock":"unlock";
        if(solenoidActive&&!mqttPulseStarted){mqttPulseStarted=true;mqttPulseStart=solenoidStartedAt;mqttAckAt(mqttPulseId,action,"started","relay_active",solenoidStartedAt);}
        if(SOLENOID_HOLD_MODE && solenoidActive && mqttPulseStarted){
            // Hold command is executed once GPIO is active, not when hold ends.
            mqttAckAt(mqttPulseId,action,"completed","relay_hold_commanded",solenoidStartedAt);
            mqttPulseTracked=false;
        }
        if(!solenoidActive&&!solenoidPending){
            bool complete=mqttPulseStarted&&uint32_t(solenoidStoppedAt-mqttPulseStart)>=SOLENOID_PULSE_MS;
            mqttAckAt(mqttPulseId,action,complete?"completed":"cancelled",complete?"pulse_finished":"stopped_before_deadline",mqttPulseStarted?solenoidStoppedAt:millis());
            mqttPulseTracked=false;
        }
    }
    if(mqttBeepTracked){
        if(remoteBeep.started&&!mqttBeepStarted){
            mqttBeepStarted=true;mqttAckAt(mqttBeepId,"buzzer","started","buzzer_active",remoteBeep.startedAt);
        }
        if(remoteBeep.finished){
            mqttAckAt(mqttBeepId,"buzzer",remoteBeep.completed?"completed":"cancelled",
                      remoteBeep.completed?"beep_finished":"stopped_before_deadline",remoteBeep.stoppedAt);
            mqttBeepTracked=false;
        }
    }
}
inline bool mqttValidId(const char* id) {
    if(!id||!*id||strlen(id)>48)return false;
    for(const char* p=id;*p;++p)if(!((*p>='a'&&*p<='z')||(*p>='A'&&*p<='Z')||(*p>='0'&&*p<='9')||*p=='-'||*p=='_'))return false;
    return true;
}
inline const char* mqttString(JsonVariantConst value) {
    if(!value.is<const char*>())return "";
    const char* s=value.as<const char*>();
    return strlen(s)==value.as<JsonString>().size()?s:""; // Embedded NUL is not a valid ID/enum suffix.
}
#if MQTT_LEGACY_COMPAT
inline void mqttLegacyCommand(JsonDocument& doc) {
    const char* id=mqttString(doc["command_id"]);
    const char* action=mqttString(doc["action"]);
    if(!mqttValidId(id)){mqttAck("",action,"rejected","invalid_command_id");return;}
    for(const auto& seen:mqttSeen)if(seen.used&&!strcmp(seen.id,id))return;
    // Strict legacy shape: partial/full shared envelopes are rejected, never downgraded.
    for(JsonPair field:doc.as<JsonObject>()){
        const char* key=field.key().c_str();
        if(field.key().size()!=strlen(key)||
           (strcmp(key,"command_id")&&strcmp(key,"action")&&strcmp(key,"state"))){
            mqttAck(id,action,"rejected","invalid_legacy_fields");return;
        }
    }
    const bool unlock=!strcmp(action,"unlock"),lock=!strcmp(action,"lock"),buzzer=!strcmp(action,"buzzer");
    if(!unlock&&!lock&&!buzzer){mqttAck(id,action,"rejected","unknown_action");return;}
    const bool hasState=!doc["state"].isUnbound();
    const char* state=hasState?mqttString(doc["state"]):"on";
    if((!buzzer&&hasState)||(buzzer&&strcmp(state,"on")&&strcmp(state,"off"))){
        mqttAck(id,action,"rejected","invalid_buzzer_state");return;
    }
    // Bounded memory: retain the last 32 validated IDs for this boot, without a TTL.
    auto& seen=mqttSeen[mqttLegacyNextSlot];
    mqttLegacyNextSlot=(mqttLegacyNextSlot+1)%MQTT_COMMAND_CACHE_SIZE;
    seen.used=true;snprintf(seen.id,sizeof seen.id,"%s",id);
    if((unlock||lock)&&!ENABLE_ACTUATORS){mqttAck(id,action,"rejected","solenoid_disabled");return;}
    if(buzzer&&!ENABLE_BUZZER){mqttAck(id,action,"rejected","buzzer_disabled");return;}
    if(unlock||lock){
        const bool energize=SOLENOID_HOLD_MODE?lock:unlock;
        const bool accepted=lock?lockLocker(true):unlockLocker(true);
        if(!accepted){mqttAck(id,action,"rejected","busy_or_cooldown");return;}
        if(energize){
            snprintf(mqttPulseId,sizeof mqttPulseId,"%s",id);mqttPulseTracked=true;mqttPulseStarted=false;
        }else{
            serviceMQTTActuatorEvents();mqttAck(id,action,"completed","output_commanded");
        }
    }else if(!strcmp(state,"off")){
        buzzerOff();serviceMQTTActuatorEvents();mqttAck(id,action,"completed","output_commanded");
    }else{
        if(!requestRemoteBeep(BUZZER_TEST_MS)){mqttAck(id,action,"rejected","buzzer_busy");return;}
        snprintf(mqttBeepId,sizeof mqttBeepId,"%s",id);mqttBeepTracked=true;mqttBeepStarted=false;
    }
}
#endif
inline void mqttCallback(char* topic,byte* payload,unsigned length) {
    if(strcmp(topic,TOPIC_COMMAND))return;
    serviceMQTTActuatorEvents(); // Settle any earlier operation before reusing its observer record.
    JsonDocument doc;
    if(length>768||deserializeJson(doc,payload,length)||!doc.is<JsonObject>()){mqttAck("","","rejected","invalid_json");return;}
#if MQTT_LEGACY_COMPAT
    mqttLegacyCommand(doc);
#else
    const char* id=mqttString(doc["command_id"]);
    const char* action=mqttString(doc["action"]);
    if(!mqttValidId(id)){mqttAck("",action,"rejected","invalid_command_id");return;}
    if(!mqttSession[0]||strcmp(mqttString(doc["session"]),mqttSession)){mqttAck(id,action,"rejected","wrong_session");return;}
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
    const char* state=mqttString(doc["state"]);
    if(!unlock&&!lock&&!buzzer){mqttAck(id,action,"rejected","unknown_action");return;}
    const bool timed=!doc["duration_ms"].isUnbound();
    if(timed&&(!buzzer||strcmp(state,"on")||!doc["duration_ms"].is<uint32_t>()||
       doc["duration_ms"].as<uint32_t>()<BUZZER_REMOTE_MIN_MS||doc["duration_ms"].as<uint32_t>()>BUZZER_REMOTE_MAX_MS)){
        mqttAck(id,action,"rejected","invalid_buzzer_duration");return;
    }
    if(buzzer&&strcmp(state,"on")&&strcmp(state,"off")){mqttAck(id,action,"rejected","invalid_buzzer_state");return;}
    if(!buzzer&&!doc["state"].isUnbound()){mqttAck(id,action,"rejected","invalid_buzzer_state");return;}
    if((unlock||lock)&&!ENABLE_ACTUATORS){mqttAck(id,action,"rejected","solenoid_disabled");return;}
    if(buzzer&&!ENABLE_BUZZER){mqttAck(id,action,"rejected","buzzer_disabled");return;}
    if(unlock){
        if(!unlockLocker(true)){mqttAck(id,action,"rejected","busy_or_cooldown");return;}
        snprintf(mqttPulseId,sizeof mqttPulseId,"%s",id);mqttPulseTracked=true;mqttPulseStarted=false;
    }else if(lock){lockLocker();serviceMQTTActuatorEvents();}
    else if(timed){
        if(!requestRemoteBeep(doc["duration_ms"].as<uint32_t>())){mqttAck(id,action,"rejected","buzzer_busy");return;}
        snprintf(mqttBeepId,sizeof mqttBeepId,"%s",id);mqttBeepTracked=true;mqttBeepStarted=false;
    }else if(!strcmp(state,"on"))buzzerOn();else buzzerOff();
    serviceMQTTActuatorEvents(); // OFF/preemption may have cancelled a prior timed beep.
    mqttAck(id,action,"accepted",(unlock||timed)?"queued":"output_commanded");
    if(!unlock&&!timed)mqttAck(id,action,"completed","output_commanded");
    if(unlock||lock){JsonDocument status;status["status"]=unlock?"unlock_commanded":"lock_commanded";mqttQueue(TOPIC_STATUS,status);}
#endif
}
inline uint16_t mqttStateBits() {
    const uint32_t now=millis();
    return (readingUsable(sensorData.motion,now,MOTION_MAX_AGE_MS,validMotion)?1:0)|
           (readingUsable(sensorData.weight,now,WEIGHT_MAX_AGE_MS,validWeight)?2:0)|
           (readingUsable(sensorData.temperature,now,TEMPERATURE_MAX_AGE_MS,validTemperature)?4:0)|
           (alertManager.temperature.active?8:0)|(alertManager.weight.active?16:0)|
           ((ENABLE_ORIENTATION_ALERTS&&alertManager.orientation.active)?32:0)|
           (uint16_t(alertManager.tamperState)<<6);
}
inline uint16_t mqttPublishedState=UINT16_MAX;
inline bool mqttStatus() {
    JsonDocument doc;mqttMetadata(doc);doc["status"]="online";doc["command_session"]=mqttSession;
#if MQTT_LEGACY_COMPAT
    doc["contract_revision"]="gateway-legacy";
    if(timedActuatorBusy())return false;
    // A non-retained online update alone would leave an old retained snapshot intact.
    if(!mqttLegacyStatusCleared){
        if(!mqttClient.publish(TOPIC_STATUS,"",true)){++mqttPublishFailures;return false;}
        mqttLegacyStatusCleared=true;
    }
#else
    doc["contract_revision"]=MQTT_CONTRACT_REVISION;
#endif
    const uint16_t state=mqttStateBits();
    doc["tamper_state"]=alertManager.tamperState==TamperState::Normal?"NORMAL":(alertManager.tamperState==TamperState::Active?"ACTIVE":"RECOVERY");
    doc["temperature_alert"]=bool(state&8);doc["weight_alert"]=bool(state&16);doc["orientation_alert"]=bool(state&32);
    doc["motion_valid"]=bool(state&1);doc["weight_valid"]=bool(state&2);doc["temperature_valid"]=bool(state&4);
    doc["outbox_dropped"]=mqttDropped;doc["publish_failures"]=mqttPublishFailures;
    if(!publishJSON(TOPIC_STATUS,doc,!MQTT_LEGACY_COMPAT))return false;
    mqttStatusDue=false;mqttLastStatus=millis();mqttPublishedState=state;return true;
}
inline void checkMQTTSensorHealth() {
    static bool started=false,previous[3]={};static uint32_t began=0;
    const uint16_t state=mqttStateBits();
    if(state!=mqttPublishedState)mqttStatusDue=true; // Also detects RECOVERY and pre-grace validity changes.
    if(!started){started=true;began=millis();}
    if(uint32_t(millis()-began)<3000)return;
    bool current[]={bool(state&1),bool(state&2),bool(state&4)};
    const char* names[]={"mpu6050","hx711","ds18b20"};
    for(unsigned i=0;i<3;++i){
        // First health report is explicit for failed sensors; healthy startup is not an alarm.
        static bool known[3]={};
        if((known[i]&&current[i]!=previous[i])||(!known[i]&&!current[i])){
            if(!MQTT_LEGACY_COMPAT||!current[i]){
            JsonDocument doc;mqttMetadata(doc);doc["event_id"]=++mqttEventSequence;
            if(!mqttEventSequence)doc["event_id"]=++mqttEventSequence;
            doc["event"]="sensor_error";doc["source_event"]="sensor_failure";doc["severity"]="medium";
            doc["reason"]="invalid_or_stale";doc["sensor"]=names[i];doc["state"]=current[i]?"clear":"active";mqttQueue(TOPIC_ALERT,doc);mqttStatusDue=true;
            }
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
    mqttNonce(mqttSession);
#if MQTT_LEGACY_COMPAT
    mqttLegacyDisconnect();
#else
    for(auto& seen:mqttSeen)seen.used=false;
#endif
    if(mqttClient.connect(mqttNetworkId,MQTT_USERNAME[0]?MQTT_USERNAME:nullptr,MQTT_PASSWORD[0]?MQTT_PASSWORD:nullptr,TOPIC_STATUS,0,!MQTT_LEGACY_COMPAT,will)){
        // A fresh clean session never accepts the preceding connection's commands.
        if(!mqttClient.subscribe(TOPIC_COMMAND)){++mqttPublishFailures;wifiClient.stop();}
        else{
#if MQTT_LEGACY_COMPAT
            mqttLegacyConnected=true;
#endif
            mqttStatusDue=true;mqttStatus();Serial.println("MQTT connected; subscription requested");
        }
    }else Serial.printf("MQTT connection failed: %d\n",mqttClient.state());
    lastAttempt=millis();
}
inline void mqttLoop() {
    if(!mqttConfigured||timedActuatorBusy())return;
    if(WiFi.status()!=WL_CONNECTED){
        wifiClient.stop();
#if MQTT_LEGACY_COMPAT
        if(mqttLegacyConnected)mqttLegacyDisconnect();
#endif
        return;
    }
    if(!mqttClient.connected()){
#if MQTT_LEGACY_COMPAT
        if(mqttLegacyConnected)mqttLegacyDisconnect();
#endif
        connectMQTT();
    }
    if(!mqttClient.connected())return;
    mqttClient.loop(); // May queue a pulse; it starts only after returning to main loop.
    if(timedActuatorBusy())return;
    if(!mqttClient.connected()){
#if MQTT_LEGACY_COMPAT
        if(mqttLegacyConnected)mqttLegacyDisconnect();
#endif
        return;
    }
    if((mqttStatusDue||uint32_t(millis()-mqttLastStatus)>=MQTT_STATUS_MS)&&!mqttStatus())return;
    if(mqttCount){auto& entry=mqttOutbox[mqttHead];if(mqttClient.publish(entry.topic,entry.body,false)){mqttHead=(mqttHead+1)%MQTT_OUTBOX_SIZE;--mqttCount;}else ++mqttPublishFailures;}
}
#endif
