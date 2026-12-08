#include <Arduino.h>
#include <string.h>

namespace {
constexpr unsigned long SerialBaud = 115200;
constexpr char ProbePrefix[] = "RC2_4A? ";
constexpr size_t PrefixLength = sizeof(ProbePrefix) - 1;
constexpr size_t TokenLength = 16;
constexpr uint8_t ValvePin = 8;
constexpr uint8_t FanPin = 9;
constexpr uint8_t PumpPin = 10;
constexpr uint8_t DriverEnablePins[] = {38, 56, 62, 24, 30};

char line[PrefixLength + TokenLength + 2];
size_t length = 0;
bool overflow = false;

void setOutput(uint8_t pin, uint8_t level) {
    digitalWrite(pin, level);
    pinMode(pin, OUTPUT);
}

void handleLine() {
    if (overflow || length != PrefixLength + TokenLength ||
        memcmp(line, ProbePrefix, PrefixLength) != 0) {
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
    Serial.print(F("RC2_4A/1 "));
    Serial.println(line + PrefixLength);
}
}  // namespace

void setup() {
    // RAMPS-Treiberausgänge deaktivieren und MOSFETs ausschalten.
    for (uint8_t pin : DriverEnablePins) {
        setOutput(pin, HIGH);
    }
    setOutput(ValvePin, LOW);
    setOutput(FanPin, LOW);
    setOutput(PumpPin, LOW);
    Serial.begin(SerialBaud);
}

void loop() {
    while (Serial.available()) {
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
}
