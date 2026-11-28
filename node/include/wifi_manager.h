#ifndef WIFI_MANAGER_H
#define WIFI_MANAGER_H

#include <WiFi.h>
#include "config.h"

inline void connectWiFi() {
    static bool initialized = false;
    static bool attempted = false;
    static uint32_t lastAttempt = 0;
    if (!initialized) {
        WiFi.mode(WIFI_STA);
        WiFi.setAutoReconnect(false); // Retry policy belongs to this scheduler.
        initialized = true;
    }
    static bool wasConnected=false;
    if (WiFi.status() == WL_CONNECTED) {
        if(!wasConnected){Serial.print("WiFi connected, IP: ");Serial.println(WiFi.localIP());}
        wasConnected=true;return;
    }
    if(wasConnected)Serial.println("WiFi disconnected; local processing continues");
    wasConnected=false;
    if (attempted && uint32_t(millis() - lastAttempt) < WIFI_RETRY_MS) return;
    attempted = true;
    lastAttempt = millis();
    Serial.println("Starting WiFi connection attempt");
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD); // Association progresses asynchronously.
}

#endif
