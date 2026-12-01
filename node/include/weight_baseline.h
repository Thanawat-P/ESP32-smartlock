#ifndef WEIGHT_BASELINE_H
#define WEIGHT_BASELINE_H

#include <Arduino.h>
#include <Preferences.h>
#include "config.h"
#include "sensor_data.h"

struct WeightBaseline {
    static constexpr unsigned WindowSize = 10;
    static constexpr long StabilityCounts = 200; // Initial noise allowance, in raw counts.
    enum class Change { None, Add, Remove, Raise, Lower };
    float pool[WEIGHT_AVERAGE_SAMPLES]{};
    float sumKg = 0;
    unsigned poolCount = 0, poolNext = 0, confirmations = 0;
    Change candidate = Change::None;
    bool stateKnown = false;
    const char* resetReason = "startup";
    uint32_t sampleGapMs = 0;

    void resetFilter(const char* reason) {
        sumKg = 0;
        poolCount = poolNext = confirmations = 0;
        candidate = Change::None;
        resetReason = reason;
    }

    float addWeight(float kg) {
        if (poolCount == WEIGHT_AVERAGE_SAMPLES) sumKg -= pool[poolNext];
        else ++poolCount;
        pool[poolNext] = kg;
        sumKg += kg;
        poolNext = (poolNext + 1) % WEIGHT_AVERAGE_SAMPLES;
        return sumKg / poolCount;
    }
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
        sampleGapMs = count ? uint32_t(now - lastSample) : 0;
        if (!rawValid(value) || sampleGapMs > WEIGHT_MAX_AGE_MS) {
            count = next = 0;
            stateKnown = false;
            resetFilter(rawValid(value) ? "sample gap" : "invalid raw");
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
        stateKnown = true;
        resetFilter("manual tare");
        return saved ? "HX711 tare applied and saved" : "HX711 tare applied in RAM; NVS save failed";
    }

    bool convert(long value, float& kg) const {
        if (!count || !baselineValid) return false;
        const long delta = value - baseline;
        if (delta < -StabilityCounts) return false;
        const float measured = delta / HX711_CALIBRATION_FACTOR;
        if (!isfinite(measured)) return false;
        kg = measured > 0.0f ? measured : 0.0f;
        return validWeight(kg);
    }

    // The alarm path retains the former median of three, independent of the
    // display deadband and averaging. Tare still uses the separate raw window.
    bool alarmWeight(float& kg) const { return convert(filtered, kg); }

    bool calculate(float& weight) {
        float instant;
        if (!convert(raw, instant)) {
            resetFilter("invalid weight");
            stateKnown = false;
            return false;
        }
        if (!stateKnown) {
            if (instant > WEIGHT_EMPTY_KG && instant < WEIGHT_LOADED_KG) return false;
            loaded = instant >= WEIGHT_LOADED_KG;
            stateKnown = true;
            resetFilter("new reading");
            weight = loaded ? addWeight(instant) : 0.0f;
            return true;
        }

        const float average = poolCount ? sumKg / poolCount : 0.0f;
        Change change = Change::None;
        if (!loaded && instant >= WEIGHT_LOADED_KG) change = Change::Add;
        else if (loaded && instant <= WEIGHT_EMPTY_KG) change = Change::Remove;
        else if (loaded && instant - average >= WEIGHT_STEP_KG) change = Change::Raise;
        else if (loaded && average - instant >= WEIGHT_STEP_KG) change = Change::Lower;

        if (change != Change::None) {
            if (candidate != change) confirmations = 0;
            candidate = change;
            if (++confirmations < WEIGHT_CONFIRM_SAMPLES) {
                weight = average;
                return true;
            }
            loaded = change != Change::Remove;
            resetFilter(change == Change::Add ? "loaded" : (loaded ? "weight step" : "empty"));
        } else {
            candidate = Change::None;
            confirmations = 0;
        }
        weight = loaded ? addWeight(instant) : 0.0f;
        return true;
    }

    void print(uint32_t now, bool weightValid, float weight) const {
        const bool fresh = count && uint32_t(now - lastSample) <= WEIGHT_MAX_AGE_MS;
        if (!fresh) {
            Serial.printf("HX711 raw=unavailable baseline=%ld valid=%u state=UNKNOWN stability=unknown baseline_mode=frozen\n",
                          baseline, unsigned(baselineValid));
            return;
        }
        float instant;
        const bool instantValid = convert(raw, instant);
        Serial.printf("HX711 raw=%ld fast_raw=%ld baseline=%ld valid=%u instant_kg=%.3f filtered_kg=%.3f state=%s samples=%u hz=%.1f reset=%s tare_window=%s\n",
                      raw, filtered, baseline, unsigned(baselineValid), instantValid ? instant : NAN,
                      weightValid ? weight : NAN, weightValid ? (loaded ? "LOADED" : "EMPTY_ESTIMATE") : "UNKNOWN",
                      poolCount, sampleGapMs ? 1000.0 / sampleGapMs : 0.0, resetReason,
                      stable(now) ? "stable" : "collecting/unstable");
    }
};

#endif
