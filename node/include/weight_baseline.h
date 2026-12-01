#ifndef WEIGHT_BASELINE_H
#define WEIGHT_BASELINE_H

#include <Arduino.h>
#include <Preferences.h>
#include "config.h"
#include "sensor_data.h"

struct WeightBaseline {
    static constexpr unsigned WindowSize = 10;
    static constexpr long StabilityCounts = 200; // Initial noise allowance, in raw counts.
    static constexpr long LoadedCounts = 2 * StabilityCounts;
    long samples[WindowSize]{};
    unsigned count = 0;
    unsigned next = 0;
    long raw = 0, filtered = 0, baseline = 0;
    uint32_t lastSample = 0;
    bool baselineValid = false;
    bool loaded = false;

    static bool rawValid(long value) {
        return value != 0 && value > -8388608L && value < 8388607L;
    }

    void restore() {
        Preferences prefs;
        if (!prefs.begin("hx711", true)) return;
        baseline = prefs.getInt("zero-v1", 0);
        prefs.end();
        baselineValid = rawValid(baseline);
    }

    void observe(long value, uint32_t now) {
        raw = value;
        if (!rawValid(value) || uint32_t(now - lastSample) > WEIGHT_MAX_AGE_MS) {
            count = next = 0;
        }
        lastSample = now;
        if (!rawValid(value)) return;
        samples[next] = value;
        next = (next + 1) % WindowSize;
        if (count < WindowSize) ++count;
        filtered = value;
        if (count >= 3) {
            const long previous = samples[(next + WindowSize - 2) % WindowSize];
            const long older = samples[(next + WindowSize - 3) % WindowSize];
            if ((previous <= value && value <= older) || (older <= value && value <= previous)) return;
            filtered = (value < previous) == (previous < older) ? previous : older;
        }
    }

    bool stable(uint32_t now) const {
        if (count != WindowSize || uint32_t(now - lastSample) > WEIGHT_MAX_AGE_MS) return false;
        long low = samples[0], high = samples[0];
        for (long value : samples) {
            if (value < low) low = value;
            if (value > high) high = value;
        }
        return high - low <= StabilityCounts;
    }

    const char* tare(uint32_t now) {
        if (!stable(now)) return "HX711 tare refused: wait for fresh, stable empty readings";
        long sum = 0;
        for (long value : samples) sum += value;
        const long zero = lroundf(float(sum) / WindowSize);
        if (!rawValid(zero)) return "HX711 tare refused: invalid zero";
        bool saved = baselineValid && baseline == zero;
        if (!saved) {
            Preferences prefs;
            if (prefs.begin("hx711", false)) {
                saved = prefs.putInt("zero-v1", zero) == sizeof(int32_t);
                prefs.end();
            }
        }
        baseline = zero;
        baselineValid = true;
        loaded = false;
        return saved ? "HX711 tare applied and saved" : "HX711 tare applied in RAM; NVS save failed";
    }

    bool calculate(float& weight) {
        if (!count || !baselineValid) return false;
        const long delta = filtered - baseline;
        if (delta >= LoadedCounts) loaded = true;
        if (delta >= -StabilityCounts && delta <= StabilityCounts && stable(lastSample)) loaded = false;
        // A large negative shift is ambiguous, so suppress it rather than publish fake zero.
        if (delta < -StabilityCounts) return false;
        const float kg = delta / HX711_CALIBRATION_FACTOR;
        if (!isfinite(kg)) return false;
        weight = kg > 0.0f ? kg : 0.0f;
        return validWeight(weight);
    }

    void print(uint32_t now, bool weightValid, float weight) const {
        const bool fresh = count && uint32_t(now - lastSample) <= WEIGHT_MAX_AGE_MS;
        if (!fresh) {
            Serial.printf("HX711 raw=unavailable baseline=%ld valid=%u state=UNKNOWN stability=unknown baseline_mode=frozen\n",
                          baseline, unsigned(baselineValid));
            return;
        }
        Serial.printf("HX711 raw=%ld filtered=%ld baseline=%ld valid=%u diff=%ld kg=%.3f state=%s stability=%s baseline_mode=frozen\n",
                      raw, filtered, baseline, unsigned(baselineValid), baselineValid ? filtered - baseline : 0L,
                      weightValid ? weight : NAN, !weightValid ? "UNKNOWN" : (loaded ? "LOADED" : (stable(now) && labs(filtered - baseline) <= StabilityCounts ? "EMPTY_ESTIMATE" : "UNKNOWN")),
                      stable(now) ? "stable" : "collecting/unstable");
    }
};

#endif
