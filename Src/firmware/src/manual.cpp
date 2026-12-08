#include "manual.h"
#include "measurements.h"
#include <math.h>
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
constexpr long MaxJogRate = 10000;
constexpr long MaxRampMs = 5000;
constexpr unsigned long LeaseMs = 250;
constexpr uint8_t AxisCount = sizeof(Drivers) / sizeof(Drivers[0]);
constexpr uint8_t FifthDriver = AxisCount - 1;
enum DriveMode : uint8_t { DrivesOff, MainDrives, AllDrives };

struct Position {
    long steps = 0;
    unsigned long reference = 0;
    bool manualReference = false;
};
Position positions[AxisCount];

struct Motion {
    unsigned long id = 0;
    unsigned long deadline = 0;
    unsigned long lastStep = 0;
    unsigned long interval = 0;
    unsigned long rampTick = 0;
    unsigned long switchSince = 0;
    unsigned long signature = 0;
    long remaining = 0, minimum = 0, maximum = 0;
    uint8_t slot = 0;
    int8_t direction = 0, seekDirection = 0, ref = 0, minSwitch = 0, maxSwitch = 0;
    bool home = false, backingOff = false, invert = false;
    bool braking = false;
    uint16_t targetRate = 0, riseMs = 0, fallMs = 0;
    float rate = 0;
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

void updateFan() {
    digitalWrite(Outputs[FanOutput], manualFan || driveMode != DrivesOff ? HIGH : LOW);
}

bool driverEnabled(DriveMode mode, uint8_t slot) {
    return mode != DrivesOff && (slot != FifthDriver || mode == AllDrives);
}

void setDrives(DriveMode mode) {
    if (driveMode == mode) return;
    stop(F("STOPP"));
    for (uint8_t slot = 0; slot < AxisCount; ++slot) {
        const bool enabled = driverEnabled(mode, slot);
        digitalWrite(Drivers[slot].enable, enabled ? LOW : HIGH);
        if (!enabled) {
            positions[slot].reference = 0;
            positions[slot].manualReference = false;
        }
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
    motion.rampTick = millis();
    motion.rate = (motion.riseMs || motion.fallMs) ? 0 : motion.targetRate;
    motion.interval = (1000000UL + motion.targetRate - 1) / motion.targetRate;
}

bool updateRamp(long distance) {
    if (!motion.riseMs && !motion.fallMs) return true;
    const unsigned long now = millis();
    const unsigned long elapsed = now - motion.rampTick;
    if (elapsed) {
        motion.rampTick = now;
        if (motion.braking) {
            motion.rate -= static_cast<float>(motion.targetRate) * elapsed / motion.fallMs;
            if (motion.rate < 1) {
                stop(F("STOPP"));
                return false;
            }
        } else {
            float ceiling = motion.targetRate;
            if (motion.fallMs) {
                const float limitSquared = 2000.0f * motion.targetRate * distance / motion.fallMs;
                if (limitSquared < ceiling * ceiling) ceiling = sqrtf(limitSquared);
            }
            const float accelerated = motion.riseMs
                ? motion.rate + static_cast<float>(motion.targetRate) * elapsed / motion.riseMs
                : motion.targetRate;
            motion.rate = accelerated < ceiling ? accelerated : ceiling;
        }
        if (motion.rate >= 1) motion.interval = static_cast<unsigned long>(ceilf(1000000.0f / motion.rate));
    }
    return motion.rate >= 1;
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

void setZero(long slot, long signature, long sensor) {
    if (slot < 0 || slot >= AxisCount || signature <= 0 || motion.direction || !driverEnabled(driveMode, slot)) return;
    if (sensor < -9 || sensor > 9 || (sensor != 0 && !active(sensor))) {
        status = F("REFERENZSCHALTER_FREI");
        return;
    }
    Position& position = positions[slot];
    position.steps = 0;
    position.reference = signature;
    position.manualReference = sensor == 0;
    status = sensor == 0 ? F("NULLPUNKT_OK") : F("REFERENZ_OK");
}

void startMotion(const long* args, long riseMs = 0, long fallMs = 0) {
    const long id = args[0], slot = args[1], mode = args[2], direction = args[3];
    const long invert = args[4], rate = args[5], span = args[6], ref = args[7];
    const long minSwitch = args[8], maxSwitch = args[9], minimum = args[10], maximum = args[11];
    const long signature = args[12], seek = args[13];
    const bool manualReference = ref == 0;
    if (id <= 0 || slot < 0 || slot >= AxisCount || (mode != 1 && mode != 2) ||
        (direction != -1 && direction != 1) || (seek != -1 && seek != 1) ||
        invert < 0 || invert > 1 || rate < 1 || rate > MaxJogRate || span < 1 || span > TravelLimit ||
        ref < -9 || ref > 9 || (manualReference && mode != 2) ||
        minSwitch < -9 || minSwitch > 9 ||
        maxSwitch < -9 || maxSwitch > 9 || minimum < -span || maximum > span ||
        minimum >= maximum || signature <= 0 ||
        riseMs < 0 || riseMs > MaxRampMs || fallMs < 0 || fallMs > MaxRampMs) {
        stop(F("STOPP"));
        status = F("PARAMETER");
        return;
    }
    if (!driverEnabled(driveMode, slot)) {
        stop(F("STOPP"));
        motion.id = id;
        status = driveMode == DrivesOff ? F("ANTRIEBE_AUS") : F("STELLER_5_AUS");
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
    if (mode == 2 && (positions[slot].reference != static_cast<unsigned long>(signature) ||
                      positions[slot].manualReference != manualReference)) {
        status = F("REFERENZ_FEHLT");
        return;
    }
    motion.slot = slot;
    motion.seekDirection = seek;
    motion.invert = invert;
    motion.targetRate = rate;
    motion.riseMs = riseMs;
    motion.fallMs = fallMs;
    motion.braking = false;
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
    if (motion.home) {
        positions[slot].reference = 0;
        positions[slot].manualReference = false;
    }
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
        Serial.write(version >= '3' ? '0' + driveMode : (driveMode == DrivesOff ? '0' : '1'));
    }
    if (version == '8' && !motion.direction) printMeasurements();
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
    long distance = motion.remaining;
    if (!motion.home) {
        const long toLimit = motion.direction > 0 ? motion.maximum - position.steps : position.steps - motion.minimum;
        if (toLimit < distance) distance = toLimit;
    }
    if (!updateRamp(distance) || micros() - motion.lastStep < motion.interval) return;
    const Driver& driver = Drivers[motion.slot];
    motion.lastStep = micros();
    digitalWrite(driver.step, HIGH);
    delayMicroseconds(5);
    digitalWrite(driver.step, LOW);
    position.steps = next;
    --motion.remaining;
}

bool manualMotionActive() {
    return motion.direction != 0;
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
    } else if (strcmp(command, "RC2_ZERO") == 0) {
        long args[2];
        if (readArguments(args, 2)) setZero(args[0], args[1], 0);
    } else if (strcmp(command, "RC2_REF") == 0) {
        long args[3];
        if (readArguments(args, 3) && args[2] != 0) setZero(args[0], args[1], args[2]);
    } else if (strcmp(command, "RC2_BRAKE") == 0) {
        long args[1];
        if (readArguments(args, 1) && motion.direction && !motion.home &&
            motion.id == static_cast<unsigned long>(args[0])) {
            if (motion.fallMs) {
                motion.braking = true;
                motion.deadline = millis() + LeaseMs;
                status = F("BREMST");
            } else {
                stop(F("STOPP"));
            }
        }
    } else if (strcmp(command, "RC2_RAMP") == 0) {
        long args[16];
        if (readArguments(args, 16)) startMotion(args, args[14], args[15]);
        else stop(F("PARAMETER"));
    } else if (strcmp(command, "RC2_RUN") == 0) {
        long args[14];
        if (readArguments(args, 14)) {
            startMotion(args);
        } else {
            stop(F("PARAMETER"));
        }
    } else if (strcmp(command, "RC2_VIEW") == 0 || strcmp(command, "RC2_VIEW2") == 0 ||
               strcmp(command, "RC2_VIEW3") == 0 || strcmp(command, "RC2_VIEW4") == 0 ||
               strcmp(command, "RC2_VIEW5") == 0 || strcmp(command, "RC2_VIEW6") == 0 ||
               strcmp(command, "RC2_VIEW7") == 0 || strcmp(command, "RC2_VIEW8") == 0) {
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
