#ifndef SENSOR_DATA_H
#define SENSOR_DATA_H

#include <stdint.h>
#include <math.h>

struct MotionData {
    float ax, ay, az;
    float gx, gy, gz;
    float magnitude, vibration;
    float gyroMagnitude;
};

template <typename T> struct SensorReading {
    T value{};
    uint32_t timestamp = 0;
    uint32_t sequence = 0;
    bool valid = false;
};

struct SensorSnapshot {
    SensorReading<MotionData> motion;
    SensorReading<float> weight;
    SensorReading<float> temperature;
    SensorReading<long> rawWeight;
};

template <typename T>
inline bool readingFresh(const SensorReading<T>& reading, uint32_t now, uint32_t maxAge) {
    return reading.valid && uint32_t(now - reading.timestamp) <= maxAge;
}

inline float vectorMagnitude(float x, float y, float z) {
    return sqrtf(x*x + y*y + z*z);
}

inline bool validMotion(const MotionData& m) {
    return isfinite(m.ax) && isfinite(m.ay) && isfinite(m.az) &&
           isfinite(m.gx) && isfinite(m.gy) && isfinite(m.gz) &&
           isfinite(vectorMagnitude(m.ax, m.ay, m.az)) &&
           isfinite(vectorMagnitude(m.gx, m.gy, m.gz));
}

inline bool validTemperature(float value) {
    return isfinite(value) && value >= -55.0f && value <= 125.0f;
}

#endif
