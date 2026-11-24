
#include <Arduino.h>
#include "config.h"

#define NOTE_C4 262
#define NOTE_D4 294
#define NOTE_E4 330
#define NOTE_F4 349
#define NOTE_G4 392

int melody[] = {
    NOTE_E4, NOTE_E4, NOTE_E4,
    NOTE_E4, NOTE_E4, NOTE_E4,
    NOTE_E4, NOTE_G4, NOTE_C4, NOTE_D4, NOTE_E4,

    NOTE_F4, NOTE_F4, NOTE_F4, NOTE_F4,
    NOTE_F4, NOTE_E4, NOTE_E4, NOTE_E4,
    NOTE_E4, NOTE_D4, NOTE_D4, NOTE_E4,
    NOTE_D4, NOTE_G4
};

int durations[] = {
    4, 4, 2,
    4, 4, 2,
    4, 4, 4, 4, 1,

    4, 4, 4, 4,
    4, 4, 4, 8,
    8, 4, 4, 4,
    2, 2
};

#define TEMPO 140
#define BUZZER_CHANNEL 0

void setup() {
    Serial.begin(115200);

    ledcSetup(BUZZER_CHANNEL, 2000, 8);
    ledcAttachPin(BUZZER_PIN, BUZZER_CHANNEL);

    Serial.println("Merry Christmas!");
}

void loop() {
    int totalNotes = sizeof(melody) / sizeof(melody[0]);

    for (int i = 0; i < totalNotes; i++) {
        int duration = (60000 * 4) / TEMPO / durations[i];

        ledcWriteTone(BUZZER_CHANNEL, melody[i]*4);
        delay(duration * 0.85);

        ledcWriteTone(BUZZER_CHANNEL, 0);
        delay(duration * 0.15);
    }

    delay(3000);
}
