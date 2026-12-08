#include <Arduino.h>
#include <string.h>
#include "manual.h"
#include "measurements.h"

// Reihenfolge entsprechend INPUT_PINS in achsprofil.py.
extern const uint8_t EndstopPins[] = {3, 2, 14, 15, 18, 19, A13, A14, A15};

namespace {
constexpr unsigned long SerialBaud = 115200;
constexpr char ProbePrefix[] = "RC2_4A? ";
constexpr char InputsPrefix[] = "RC2_IO? ";
constexpr size_t PrefixLength = sizeof(ProbePrefix) - 1;
static_assert(sizeof(InputsPrefix) == sizeof(ProbePrefix), "Command prefix length mismatch");
constexpr size_t TokenLength = 16;
constexpr uint8_t ValvePin = 8;
constexpr uint8_t FanPin = 9;
constexpr uint8_t PumpPin = 10;
char line[128];
size_t length = 0;
bool overflow = false;

void setOutput(uint8_t pin, uint8_t level) {
    digitalWrite(pin, level);
    pinMode(pin, OUTPUT);
}

void handleLine() {
    if (overflow) {
        return;
    }
    line[length] = '\0';
    if (handleManual(line) || length != PrefixLength + TokenLength) return;
    const bool readInputs = memcmp(line, InputsPrefix, PrefixLength) == 0;
    if (!readInputs && memcmp(line, ProbePrefix, PrefixLength) != 0) {
        return;
    }
    for (size_t i = PrefixLength; i < length; ++i) {
        char character = line[i];
        if (!((character >= '0' && character <= '9') ||
              (character >= 'a' && character <= 'f'))) {
            return;
        }
    }
    line[length] = '\0';
    Serial.print(readInputs ? F("RC2_IO/1 ") : F("RC2_4A/1 "));
    Serial.print(line + PrefixLength);
    if (readInputs) {
        Serial.write(' ');
        for (uint8_t pin : EndstopPins) {
            Serial.write(digitalRead(pin) == HIGH ? '1' : '0');
        }
    }
    Serial.println();
}
}  // namespace

void setup() {
    setupManual();
    setOutput(ValvePin, LOW);
    setOutput(FanPin, LOW);
    setOutput(PumpPin, LOW);
    for (uint8_t pin : EndstopPins) {
        pinMode(pin, INPUT_PULLUP);
    }
    Serial.begin(SerialBaud);
    setupMeasurements();
}

void loop() {
    while (Serial.available()) {
        updateMotion();
        const char character = static_cast<char>(Serial.read());
        if (character == '\n') {
            if (length != 0 && line[length - 1] == '\r') {
                --length;
            }
            handleLine();
            length = 0;
            overflow = false;
        } else if (length < sizeof(line) - 1) {
            line[length++] = character;
        } else {
            overflow = true;
        }
    }
    updateMotion();
    if (!manualMotionActive() && !Serial.available()) updateMeasurements();
}
