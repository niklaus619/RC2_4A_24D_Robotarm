#include "manual.h"
#include <stdlib.h>
#include <string.h>

extern const uint8_t EndstopPins[9];

namespace {
struct Driver { uint8_t step, direction, enable; };
constexpr Driver Drivers[] = {
    {54, 55, 38}, {60, 61, 56}, {46, 48, 62}, {26, 28, 24}, {36, 34, 30},
};
constexpr uint8_t Outputs[] = {8, 9, 10};
constexpr uint8_t FanOutput = 1;  // DO 2 / D9
constexpr long TravelLimit = 1000000L;
constexpr unsigned long LeaseMs = 250;
constexpr uint8_t AxisCount = sizeof(Drivers) / sizeof(Drivers[0]);
constexpr uint8_t E1Slot = AxisCount - 1;
enum DriveMode : uint8_t { DrivesOff, MainDrives, AllDrives };

struct Position { long steps = 0; unsigned long reference = 0; };
Position positions[AxisCount];

struct Motion {
    unsigned long id = 0;
    unsigned long deadline = 0;
    unsigned long lastStep = 0;
    unsigned long interval = 0;
    unsigned long switchSince = 0;
    unsigned long signature = 0;
    long remaining = 0, minimum = 0, maximum = 0;
    uint8_t slot = 0;
    int8_t direction = 0, seekDirection = 0, ref = 0, minSwitch = 0, maxSwitch = 0;
    bool home = false, backingOff = false, invert = false;
};
Motion motion;
const __FlashStringHelper* status = nullptr;
DriveMode driveMode = DrivesOff;
bool manualFan = false;

void stop(const __FlashStringHelper* reason) {
    if (motion.direction) {
        motion.direction = 0;
        status = reason;
    }
}

bool driverEnabled(DriveMode mode, uint8_t slot) {
    return mode != DrivesOff && (slot != E1Slot || mode == AllDrives);
}

void updateFan() {
    digitalWrite(Outputs[FanOutput], manualFan || driveMode != DrivesOff ? HIGH : LOW);
}

void setDrives(DriveMode mode) {
    if (driveMode == mode) return;
    stop(F("STOPP"));
    for (uint8_t slot = 0; slot < AxisCount; ++slot) {
        const bool enabled = driverEnabled(mode, slot);
        digitalWrite(Drivers[slot].enable, enabled ? LOW : HIGH);
        if (!enabled) positions[slot].reference = 0;
    }
    driveMode = mode;
    updateFan();
    status = mode == DrivesOff ? F("ANTRIEBE_AUS") : F("BEREIT");
}

bool active(int8_t sensor) {
    return sensor && digitalRead(EndstopPins[abs(sensor) - 1]) == (sensor > 0 ? HIGH : LOW);
}

void setDirection(int8_t value) {
    motion.direction = value;
    digitalWrite(Drivers[motion.slot].direction, (value > 0) != motion.invert);
    motion.lastStep = micros();
}

bool readArguments(long* values, uint8_t count) {
    for (uint8_t i = 0; i < count; ++i) {
        char* token = strtok(nullptr, " ");
        if (!token) return false;
        char* end;
        values[i] = strtol(token, &end, 10);
        if (*end || end == token) return false;
    }
    return strtok(nullptr, " ") == nullptr;
}

void startMotion(const long (&args)[14]) {
    const long id = args[0], slot = args[1], mode = args[2], direction = args[3];
    const long invert = args[4], rate = args[5], span = args[6], ref = args[7];
    const long minSwitch = args[8], maxSwitch = args[9], minimum = args[10], maximum = args[11];
    const long signature = args[12], seek = args[13];
    if (id <= 0 || slot < 0 || slot >= AxisCount || (mode != 1 && mode != 2) ||
        (direction != -1 && direction != 1) || (seek != -1 && seek != 1) ||
        invert < 0 || invert > 1 || rate < 1 || rate > 400 || span < 1 || span > TravelLimit ||
        ref < -9 || ref > 9 || ref == 0 || minSwitch < -9 || minSwitch > 9 ||
        maxSwitch < -9 || maxSwitch > 9 || minimum < -span || maximum > span ||
        minimum >= maximum || signature <= 0) {
        stop(F("STOPP"));
        status = F("PARAMETER");
        return;
    }
    if (!driverEnabled(driveMode, slot)) {
        stop(F("STOPP"));
        motion.id = id;
        status = driveMode == DrivesOff ? F("ANTRIEBE_AUS") : F("E1_AUS");
        return;
    }
    if (motion.id == static_cast<unsigned long>(id)) {
        if (motion.direction && static_cast<long>(millis() - motion.deadline) < 0) {
            motion.deadline = millis() + LeaseMs;
        }
        return;
    }
    stop(F("STOPP"));
    motion.id = id;
    if (mode == 2 && positions[slot].reference != static_cast<unsigned long>(signature)) {
        status = F("REFERENZ_FEHLT");
        return;
    }
    motion.slot = slot;
    motion.seekDirection = seek;
    motion.invert = invert;
    motion.interval = 1000000UL / rate;
    motion.remaining = span;
    motion.switchSince = 0;
    motion.ref = ref;
    motion.minSwitch = minSwitch;
    motion.maxSwitch = maxSwitch;
    motion.minimum = minimum;
    motion.maximum = maximum;
    motion.signature = signature;
    motion.home = mode == 1;
    motion.backingOff = motion.home && active(ref);
    if (motion.home) positions[slot].reference = 0;
    motion.deadline = millis() + LeaseMs;
    setDirection(motion.home ? (motion.backingOff ? -seek : seek) : direction);
    status = F("FAEHRT");
}

void view(uint8_t slot, char version) {
    Serial.print(F("RC2_VIEW/"));
    Serial.write(version);
    Serial.write(' ');
    Serial.print(slot);
    Serial.write(' ');
    Serial.print(positions[slot].steps);
    Serial.write(' ');
    Serial.print(positions[slot].reference);
    Serial.write(' ');
    Serial.print(status ? status : F("ANTRIEBE_AUS"));
    Serial.write(' ');
    for (uint8_t i = 0; i < 9; ++i) Serial.write(digitalRead(EndstopPins[i]) ? '1' : '0');
    Serial.write(' ');
    for (uint8_t pin : Outputs) Serial.write(digitalRead(pin) ? '1' : '0');
    if (version != '1') {
        Serial.write(' ');
        Serial.write(version == '3' ? '0' + driveMode : (driveMode == DrivesOff ? '0' : '1'));
    }
    Serial.println();
}
}  // namespace

void setupManual() {
    for (const Driver& driver : Drivers) {
        digitalWrite(driver.enable, HIGH);
        pinMode(driver.enable, OUTPUT);
        digitalWrite(driver.step, LOW);
        pinMode(driver.step, OUTPUT);
        digitalWrite(driver.direction, LOW);
        pinMode(driver.direction, OUTPUT);
    }
}

void updateMotion() {
    if (!motion.direction) return;
    if (static_cast<long>(millis() - motion.deadline) >= 0) {
        stop(F("ZEITUEBERWACHUNG"));
        return;
    }
    Position& position = positions[motion.slot];
    const bool referenceActive = active(motion.ref);
    if (motion.home && motion.backingOff && !referenceActive) {
        motion.backingOff = false;
        setDirection(motion.seekDirection);
        return;
    }
    if (motion.home && !motion.backingOff && referenceActive) {
        const unsigned long now = millis();
        if (motion.switchSince == 0) motion.switchSince = now | 1UL;
        if (static_cast<long>(now - motion.switchSince) < 5) return;
        position.steps = 0;
        position.reference = motion.signature;
        stop(F("REFERENZ_OK"));
        return;
    }
    motion.switchSince = 0;
    if ((motion.direction < 0 && active(motion.minSwitch)) ||
        (motion.direction > 0 && active(motion.maxSwitch)) ||
        (!motion.home && motion.direction == motion.seekDirection && referenceActive)) {
        stop(F("ENDSCHALTER"));
        return;
    }
    const long next = position.steps + motion.direction;
    if (!motion.home && ((motion.direction < 0 && next < motion.minimum) ||
                        (motion.direction > 0 && next > motion.maximum))) {
        stop(F("SOFTWAREGRENZE"));
        return;
    }
    if (motion.remaining == 0 || next < -2 * TravelLimit || next > 2 * TravelLimit) {
        stop(F("MESSWEG"));
        return;
    }
    if (micros() - motion.lastStep < motion.interval) return;
    const Driver& driver = Drivers[motion.slot];
    motion.lastStep = micros();
    digitalWrite(driver.step, HIGH);
    delayMicroseconds(5);
    digitalWrite(driver.step, LOW);
    position.steps = next;
    --motion.remaining;
}

bool handleManual(char* line) {
    if (strncmp(line, "RC2_", 4) != 0 || strchr(line, '?')) return false;
    const char* command = strtok(line, " ");
    if (strcmp(command, "RC2_STOP") == 0) {
        stop(F("STOPP"));
    } else if (strcmp(command, "RC2_EN") == 0) {
        long args[1];
        if (readArguments(args, 1) && args[0] >= DrivesOff && args[0] <= AllDrives) {
            setDrives(static_cast<DriveMode>(args[0]));
        }
    } else if (strcmp(command, "RC2_RUN") == 0) {
        long args[14];
        if (readArguments(args, 14)) {
            startMotion(args);
        } else {
            stop(F("PARAMETER"));
        }
    } else if (strcmp(command, "RC2_VIEW") == 0 || strcmp(command, "RC2_VIEW2") == 0 ||
               strcmp(command, "RC2_VIEW3") == 0) {
        long args[1];
        const char version = command[8] ? command[8] : '1';
        if (readArguments(args, 1) && args[0] >= 0 && args[0] < AxisCount) view(args[0], version);
    } else if (strcmp(command, "RC2_DO") == 0) {
        long args[2];
        if (readArguments(args, 2) && args[0] >= 0 && args[0] < 3 && (args[1] == 0 || args[1] == 1)) {
            if (args[0] == FanOutput) {
                manualFan = args[1] == 1;
                updateFan();
            } else {
                digitalWrite(Outputs[args[0]], args[1]);
            }
        }
    }
    return true;
}
