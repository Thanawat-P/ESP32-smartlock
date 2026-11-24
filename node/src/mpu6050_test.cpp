
#include <Arduino.h>
#include <Wire.h>
#include <Adafruit_MPU6050.h>
#include <Adafruit_Sensor.h>
#include "config.h"

Adafruit_MPU6050 mpu;

void setup() {
    Serial.begin(115200);
    delay(1000);

    Wire.begin(MPU_SDA, MPU_SCL);

    if (!mpu.begin(0x68, &Wire)) {
        Serial.println("MPU6050 not found!");
        while (true) {
            delay(1000);
        }
    }

    mpu.setAccelerometerRange(MPU6050_RANGE_8_G);
    mpu.setGyroRange(MPU6050_RANGE_500_DEG);
    mpu.setFilterBandwidth(MPU6050_BAND_21_HZ);

    Serial.println("MPU6050 Ready!");
}

void loop() {
    sensors_event_t a, g, temp;

    mpu.getEvent(&a, &g, &temp);

    Serial.printf(
        "Accel (m/s^2): X=%.2f Y=%.2f Z=%.2f\n",
        a.acceleration.x,
        a.acceleration.y,
        a.acceleration.z
    );

    Serial.printf(
        "Gyro (rad/s): X=%.2f Y=%.2f Z=%.2f\n",
        g.gyro.x,
        g.gyro.y,
        g.gyro.z
    );

    Serial.println("--------------------");

    delay(800);
}
