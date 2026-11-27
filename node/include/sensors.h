#ifndef SENSORS_H
#define SENSORS_H

#include <Arduino.h>
#include <Wire.h>
#include <HX711.h>
#include <Adafruit_MPU6050.h>
#include <Adafruit_Sensor.h>
#include <OneWire.h>
#include <DallasTemperature.h>

#include "config.h"

// Sensor objects
inline HX711 scale;
inline bool mpuReady = false;
inline Adafruit_MPU6050 mpu;

inline OneWire oneWire(TEMP_PIN);
inline DallasTemperature tempSensor(&oneWire);

// Temperature conversion
inline unsigned long tempRequestTime = 0;
inline bool tempConversionPending = false;

// Motion data structure
struct MotionData {
    float ax;
    float ay;
    float az;
    float gx;
    float gy;
    float gz;
    float magnitude;
    float vibration;
};

// =====================================
// INITIALIZE SENSORS
// =====================================

inline void initSensors() {

    // Load Cell
    scale.begin(HX711_DOUT, HX711_SCK);
    scale.set_scale(HX711_CALIBRATION_FACTOR);
    scale.set_offset(HX711_ZERO_OFFSET);
    // Never auto-tare on reboot: a stored item may still be on the scale.

    Serial.println("HX711 initialized");

    // MPU6050
    Wire.begin(MPU_SDA, MPU_SCL);

    mpuReady = mpu.begin();
    if (!mpuReady) {
        Serial.println("MPU6050 initialization failed!");
    } else {

        mpu.setAccelerometerRange(
            MPU6050_RANGE_2_G
        );

        mpu.setFilterBandwidth(
            MPU6050_BAND_21_HZ
        );

        Serial.println("MPU6050 initialized");
    }

    // DS18B20
    tempSensor.begin();

    tempSensor.setWaitForConversion(false);

    Serial.println("DS18B20 initialized");

    // Start first temperature conversion
    tempSensor.requestTemperatures();

    tempRequestTime = millis();
    tempConversionPending = true;
}

// =====================================
// READ LOAD CELL
// =====================================

inline bool readWeight(float &weight) {

    if (!HX711_CALIBRATED || !scale.is_ready()) {
        return false;
    }

    weight = scale.get_units(1);

    return true;
}

// =====================================
// READ MPU6050
// =====================================

inline bool readMotion(MotionData &data) {

    if (!mpuReady) return false;
    sensors_event_t a, g, temp;

    mpu.getEvent(&a, &g, &temp);

    data.ax = a.acceleration.x;
    data.ay = a.acceleration.y;
    data.az = a.acceleration.z;

    data.gx = g.gyro.x;
    data.gy = g.gyro.y;
    data.gz = g.gyro.z;

    data.magnitude = sqrt(
        data.ax * data.ax +
        data.ay * data.ay +
        data.az * data.az
    );

    data.vibration = abs(
        data.magnitude - 9.80665f
    );

    return true;
}

// =====================================
// READ TEMPERATURE
// =====================================

inline bool readTemperature(float &temperature) {

    if (!tempConversionPending) {
        return false;
    }

    if (millis() - tempRequestTime < 750) {
        return false;
    }

    temperature = tempSensor.getTempCByIndex(0);

    // Start next conversion
    tempSensor.requestTemperatures();

    tempRequestTime = millis();

    if (temperature == DEVICE_DISCONNECTED_C) {
        return false;
    }

    return true;
}

#endif
