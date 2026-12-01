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
#include "sensor_data.h"
#include "weight_baseline.h"

inline WeightBaseline weightBaseline;
// Sensor objects
inline HX711 scale;
inline bool mpuReady = false;
inline Adafruit_MPU6050 mpu;

inline OneWire oneWire(TEMP_PIN);
inline DallasTemperature tempSensor(&oneWire);

// Temperature conversion
inline unsigned long tempRequestTime = 0;
inline bool tempConversionPending = false;

// Latest measurements are shared by alerts and reporting; only polling reads I/O.
inline SensorSnapshot sensorData;
inline uint32_t lastMotionSample = 0, lastWeightSample = 0, lastTemperatureSample = 0;
inline uint32_t motionMaxGapMs = 0;
inline bool motionAttempted = false, weightAttempted = false, temperatureAttempted = false;
inline DeviceAddress temperatureAddress;
inline bool temperatureAddressReady = false;

inline void tareWeight() {
    if (!HX711_CALIBRATED) return;
    if (!weightBaseline.stable(millis())) {
        Serial.println("HX711 tare refused: wait for fresh, stable empty readings");
        return;
    }
    Serial.println(weightBaseline.tare(millis()));
    sensorData.weight.valid = sensorData.fastWeight.valid = false;
}

inline void reportWeightDebug() {
#if HX711_WEIGHT_DIAGNOSTICS
    const auto& sample = sensorData.weight;
    const uint32_t now = millis();
    weightBaseline.print(now, readingFresh(sample, now, WEIGHT_MAX_AGE_MS), sample.value);
#endif
}

// =====================================
// INITIALIZE SENSORS
// =====================================

inline void initSensors() {

    sensorData = {};
    motionAttempted = weightAttempted = temperatureAttempted = false;
    motionMaxGapMs = 0;

    // Load Cell
    scale.begin(HX711_DOUT, HX711_SCK);
    weightBaseline = {};
    if (HX711_CALIBRATED) weightBaseline.restore();

    Serial.println("HX711 initialized");

    // MPU6050
    Wire.begin(MPU_SDA, MPU_SCL);
    Wire.setTimeOut(I2C_TIMEOUT_MS);

    mpuReady = mpu.begin(0x68, &Wire);
    if (!mpuReady) {
        Serial.println("MPU6050 initialization failed!");
    } else {

        mpu.setAccelerometerRange(
            MPU6050_RANGE_2_G
        );

        mpu.setGyroRange(MPU6050_RANGE_500_DEG);

        mpu.setFilterBandwidth(
            MPU6050_BAND_21_HZ
        );

        Serial.println("MPU6050 initialized");
    }

    // DS18B20
    tempSensor.begin();

    tempSensor.setWaitForConversion(false);
    temperatureAddressReady = tempSensor.getAddress(temperatureAddress, 0);

    Serial.println("DS18B20 initialized");

    // Start first temperature conversion
    tempSensor.requestTemperatures();

    tempRequestTime = millis();
    tempConversionPending = true;
}

// =====================================
// READ LOAD CELL
// =====================================

// =====================================
// READ MPU6050
// =====================================

inline bool readMotion(MotionData &data) {

    if (!mpuReady) return false;
    // Adafruit getEvent() returns true even if its internal bus read fails.
    // Use a checked burst, with the same 2g / 500 deg/s scaling configured above.
    Wire.beginTransmission(uint8_t(0x68));
    Wire.write(uint8_t(0x3B)); // ACCEL_XOUT_H; accel, temperature, gyro = 14 bytes.
    if (Wire.endTransmission(false) != 0) return false;
    if (Wire.requestFrom(uint8_t(0x68), size_t(14), true) != 14) return false;
    uint8_t bytes[14];
    for (unsigned i = 0; i < sizeof(bytes); ++i) {
        if (!Wire.available()) return false;
        bytes[i] = Wire.read();
    }
    auto signedWord = [&bytes](unsigned i) {
        return int16_t((uint16_t(bytes[i]) << 8) | bytes[i+1]);
    };
    const float accelScale = 9.80665f / 16384.0f;
    const float gyroScale = 0.017453292519943295f / 65.5f;
    data.ax = signedWord(0) * accelScale;
    data.ay = signedWord(2) * accelScale;
    data.az = signedWord(4) * accelScale;
    data.gx = signedWord(8) * gyroScale;
    data.gy = signedWord(10) * gyroScale;
    data.gz = signedWord(12) * gyroScale;
    data.gyroMagnitude = vectorMagnitude(data.gx, data.gy, data.gz);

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

    // Cache address to avoid a 1-Wire ROM search on every read.
    if (!temperatureAddressReady) return false;
    temperature = tempSensor.getTempC(temperatureAddress);

    // Start next conversion
    tempSensor.requestTemperatures();

    tempRequestTime = millis();

    if (!validTemperature(temperature)) {
        return false;
    }

    return true;
}

// One attempt per due sensor, no catch-up loop and no conversion waits.
// service keeps actuator updates between synchronous bus transactions.
inline void pollSensors(void (*service)() = nullptr) {
    uint32_t now = millis();
    if (!motionAttempted || uint32_t(now - lastMotionSample) >= MOTION_SAMPLE_MS) {
        if (motionAttempted) {
            uint32_t gap = now - lastMotionSample;
            if (gap > motionMaxGapMs) motionMaxGapMs = gap;
        }
        motionAttempted = true;
        lastMotionSample = now;
        MotionData motion{};
        sensorData.motion.valid = readMotion(motion) && validMotion(motion);
        if (sensorData.motion.valid) sensorData.motion.value = motion;
        sensorData.motion.timestamp = millis();
        ++sensorData.motion.sequence;
    }
    if (service) service();
    now = millis();
    // Not-ready is not a new measurement. Retain the last sample until stale,
    // and recheck next loop rather than losing an extra 100 ms conversion slot.
    if ((!weightAttempted || uint32_t(now - lastWeightSample) >= WEIGHT_SAMPLE_MS) && scale.is_ready()) {
        weightAttempted = true;
        lastWeightSample = now;
        sensorData.weight.valid = sensorData.fastWeight.valid = false;
        const long raw = scale.read();
        sensorData.rawWeight.value = raw;
        sensorData.rawWeight.valid = WeightBaseline::rawValid(raw);
#if HX711_CALIBRATED
        weightBaseline.observe(raw, millis());
        sensorData.weight.valid = weightBaseline.calculate(sensorData.weight.value);
        sensorData.fastWeight.valid = weightBaseline.alarmWeight(sensorData.fastWeight.value);
#endif
        sensorData.weight.timestamp = sensorData.rawWeight.timestamp = millis();
        ++sensorData.weight.sequence;
        sensorData.fastWeight.timestamp = sensorData.weight.timestamp;
        sensorData.fastWeight.sequence = sensorData.weight.sequence;
        ++sensorData.rawWeight.sequence;
    }
    // A not-ready cache ages out permanently until a new valid sample arrives;
    // it must not become fresh again after a complete millis() rollover.
    if (!readingFresh(sensorData.weight, millis(), WEIGHT_MAX_AGE_MS)) sensorData.weight.valid = false;
    if (!readingFresh(sensorData.fastWeight, millis(), WEIGHT_MAX_AGE_MS)) sensorData.fastWeight.valid = false;
    if (!readingFresh(sensorData.rawWeight, millis(), WEIGHT_MAX_AGE_MS)) sensorData.rawWeight.valid = false;
    if (service) service();
    now = millis();
    if (uint32_t(now - tempRequestTime) >= 750 &&
        (!temperatureAttempted || uint32_t(now - lastTemperatureSample) >= TEMPERATURE_SAMPLE_MS)) {
        temperatureAttempted = true;
        lastTemperatureSample = now;
        float temperature;
        sensorData.temperature.valid = readTemperature(temperature);
        if (sensorData.temperature.valid) sensorData.temperature.value = temperature;
        sensorData.temperature.timestamp = millis();
        ++sensorData.temperature.sequence;
    }
    if (service) service();
}

#endif
