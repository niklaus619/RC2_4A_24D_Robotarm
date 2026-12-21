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
constexpr long MaxProductionRate = 800000;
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
    long remaining = 0, span = 0, minimum = 0, maximum = 0;
    uint8_t slot = 0;
    int8_t direction = 0, seekDirection = 0, ref = 0, minSwitch = 0, maxSwitch = 0;
    bool home = false, invert = false, homeComplete = false, jobMember = false;
    uint8_t homePhase = 0;
    int8_t blockedSwitch = 0;
    bool braking = false;
    uint32_t targetRate = 0, fineRate = 0;
    uint16_t riseMs = 0, fallMs = 0;
    float rate = 0;
    const __FlashStringHelper* status = nullptr;
    bool pending = false;
    long target = 0;
    unsigned long positioningStartedAt = 0, positioningDurationMs = 0;
};
Motion motions[AxisCount];
DriveMode driveMode = DrivesOff;
bool manualFan = false;
struct HomeJob {
    unsigned long id = 0;
    bool running = false;
    bool firstStage = false;
    bool positioning = false;
    bool positionRatesReady = false;
    int8_t blockedSlot = -1;
    int8_t blockedSwitch = 0;
    const __FlashStringHelper* status = nullptr;
};
HomeJob homeJob;

constexpr uint8_t PathCapacity = 8;
constexpr uint16_t MaxPathSegments = 1000;
struct PathSegment {
    long targets[4];
    uint16_t rates[4];
};
struct LinearPath {
    PathSegment queue[PathCapacity];
    uint8_t slots[4];
    uint8_t head = 0, count = 0;
    uint16_t total = 0, received = 0, started = 0;
    unsigned long deadline = 0;
};
LinearPath linearPath;

enum HomePhase : uint8_t { HomeNone, HomeInitialBackoff, HomeFastSeek, HomeRelease, HomeFineSeek };

bool anyMotionActive() {
    for (const Motion& motion : motions) {
        if (motion.direction) return true;
    }
    return false;
}

void stop(Motion& motion, const __FlashStringHelper* reason) {
    if (motion.direction) motion.direction = 0;
    motion.status = reason;
}

void stopAll(const __FlashStringHelper* reason) {
    linearPath.total = 0;
    if (homeJob.running) {
        for (uint8_t slot = 0; slot < AxisCount; ++slot) {
            Motion& motion = motions[slot];
            if (!motion.jobMember || motion.id != homeJob.id) continue;
            positions[slot].reference = 0;
            positions[slot].manualReference = false;
        }
        homeJob.running = false;
        homeJob.status = F("STOP");
    }
    for (Motion& motion : motions) {
        motion.pending = false;
        if (motion.direction) stop(motion, reason);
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
    stopAll(F("STOPP"));
    for (uint8_t slot = 0; slot < AxisCount; ++slot) {
        const bool enabled = driverEnabled(mode, slot);
        digitalWrite(Drivers[slot].enable, enabled ? LOW : HIGH);
        if (!enabled) {
            positions[slot].reference = 0;
            positions[slot].manualReference = false;
        }
        motions[slot].status = mode == DrivesOff ? F("ANTRIEBE_AUS") : F("BEREIT");
    }
    driveMode = mode;
    updateFan();
}

bool active(int8_t sensor) {
    return sensor && digitalRead(EndstopPins[abs(sensor) - 1]) == (sensor > 0 ? HIGH : LOW);
}

void setDirection(Motion& motion, int8_t value) {
    motion.direction = value;
    digitalWrite(Drivers[motion.slot].direction, (value > 0) != motion.invert);
    motion.lastStep = micros();
    motion.rampTick = millis();
    motion.rate = (motion.riseMs || motion.fallMs) ? 0 : motion.targetRate;
    motion.interval = (1000000UL + motion.targetRate - 1) / motion.targetRate;
}

bool updateRamp(Motion& motion, long distance) {
    if (!motion.riseMs && !motion.fallMs) return true;
    const unsigned long now = millis();
    const unsigned long elapsed = now - motion.rampTick;
    if (elapsed) {
        motion.rampTick = now;
        if (motion.braking) {
            motion.rate -= static_cast<float>(motion.targetRate) * elapsed / motion.fallMs;
            if (motion.rate < 1) {
                stop(motion, F("STOPP"));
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
    if (slot < 0 || slot >= AxisCount || signature <= 0 || anyMotionActive() || homeJob.running ||
        !driverEnabled(driveMode, slot)) return;
    Motion& motion = motions[slot];
    if (sensor < -9 || sensor > 9 || (sensor != 0 && !active(sensor))) {
        motion.status = F("REFERENZSCHALTER_FREI");
        return;
    }
    Position& position = positions[slot];
    position.steps = 0;
    position.reference = signature;
    position.manualReference = sensor == 0;
    motion.status = sensor == 0 ? F("NULLPUNKT_OK") : F("REFERENZ_OK");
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
        stopAll(F("STOPP"));
        motions[slot >= 0 && slot < AxisCount ? slot : 0].status = F("PARAMETER");
        return;
    }
    if (homeJob.running) {
        motions[slot].status = F("JOB_AKTIV");
        return;
    }
    if (!driverEnabled(driveMode, slot)) {
        stopAll(F("STOPP"));
        motions[slot].id = id;
        motions[slot].status = driveMode == DrivesOff ? F("ANTRIEBE_AUS") : F("STELLER_5_AUS");
        return;
    }
    Motion& current = motions[slot];
    if (current.id == static_cast<unsigned long>(id)) {
        if (current.direction && static_cast<long>(millis() - current.deadline) < 0) {
            current.deadline = millis() + LeaseMs;
        }
        return;
    }
    stopAll(F("STOPP"));
    current = Motion{};
    current.id = id;
    if (mode == 2 && (positions[slot].reference != static_cast<unsigned long>(signature) ||
                      positions[slot].manualReference != manualReference)) {
        current.status = F("REFERENZ_FEHLT");
        return;
    }
    current.slot = slot;
    current.seekDirection = seek;
    current.invert = invert;
    current.targetRate = rate;
    current.fineRate = rate / 5 < 1 ? 1 : rate / 5;
    current.span = span;
    current.riseMs = riseMs;
    current.fallMs = fallMs;
    current.braking = false;
    current.remaining = span;
    current.switchSince = 0;
    current.ref = ref;
    current.minSwitch = minSwitch;
    current.maxSwitch = maxSwitch;
    current.minimum = minimum;
    current.maximum = maximum;
    current.signature = signature;
    current.home = mode == 1;
    current.homeComplete = false;
    current.homePhase = current.home && active(ref) ? HomeInitialBackoff : HomeFastSeek;
    if (current.home) {
        positions[slot].reference = 0;
        positions[slot].manualReference = false;
    }
    current.deadline = millis() + LeaseMs;
    setDirection(current, current.home && current.homePhase == HomeInitialBackoff ? -seek :
                 (current.home ? seek : direction));
    current.status = F("FAEHRT");
}

void activateJobAxis(Motion& motion) {
    motion.pending = false;
    motion.deadline = millis() + LeaseMs;
    if (motion.home) {
        motion.homePhase = active(motion.ref) ? HomeInitialBackoff : HomeFastSeek;
        setDirection(motion, motion.homePhase == HomeInitialBackoff ? -motion.seekDirection : motion.seekDirection);
    } else {
        const long delta = motion.target - positions[motion.slot].steps;
        if (!delta) {
            motion.homeComplete = true;
            motion.status = F("POSITION_OK");
            return;
        }
        setDirection(motion, delta < 0 ? -1 : 1);
        motion.positioningStartedAt = motion.rampTick;
    }
    motion.status = F("FAEHRT");
}

void keepJob(unsigned long id) {
    if (!homeJob.running || homeJob.id != id) return;
    if (linearPath.total) linearPath.deadline = millis() + LeaseMs;
    for (Motion& motion : motions) {
        if (motion.jobMember && motion.direction) motion.deadline = millis() + LeaseMs;
    }
}

void startHomeAll(const long* args, bool positioning = false) {
    const unsigned long id = args[0];
    if (id == 0) {
        homeJob.positionRatesReady = false;
        homeJob.status = F("PARAMETER");
        return;
    }
    if (homeJob.id == id) {
        keepJob(id);
        return;
    }
    linearPath.total = 0;
    homeJob.positionRatesReady = false;
    if (homeJob.running) {
        for (Motion& motion : motions) {
            if (motion.jobMember && motion.id == homeJob.id && motion.direction) {
                stop(motion, F("JOB_ABBRUCH"));
            }
            if (motion.jobMember && motion.id == homeJob.id) {
                positions[motion.slot].reference = 0;
                positions[motion.slot].manualReference = false;
                if (motion.homeComplete) motion.status = F("JOB_ABBRUCH");
            }
        }
        homeJob.running = false;
        homeJob.id = id;
        homeJob.blockedSlot = -1;
        homeJob.status = F("BUSY");
        return;
    }
    homeJob.id = id;
    homeJob.blockedSlot = -1;
    if (anyMotionActive()) {
        homeJob.status = F("BUSY");
        return;
    }

    bool used[AxisCount] = {};
    const uint8_t fields = positioning ? 15 : 12;
    const long maxRate = positioning ? MaxProductionRate : MaxJogRate;
    for (uint8_t index = 0; index < 4; ++index) {
        const long* axis = args + 1 + index * fields;
        const long slot = axis[0], invert = axis[1], rate = axis[2], fineRate = axis[3];
        const long span = axis[4], ref = axis[5], minSwitch = axis[6], maxSwitch = axis[7];
        const long signature = axis[8], seek = axis[9], riseMs = axis[10], fallMs = axis[11];
        if (slot < 0 || slot >= AxisCount || used[slot] || invert < 0 || invert > 1 ||
            rate < 1 || rate > maxRate || fineRate < 1 || fineRate > rate ||
            span < 1 || span > TravelLimit || ref < -9 || ref > 9 || ref == 0 ||
            minSwitch < -9 || minSwitch > 9 || maxSwitch < -9 || maxSwitch > 9 ||
            signature <= 0 || (seek != -1 && seek != 1) ||
            riseMs < 0 || riseMs > MaxRampMs || fallMs < 0 || fallMs > MaxRampMs) {
            homeJob.status = F("PARAMETER");
            return;
        }
        if (!driverEnabled(driveMode, slot)) {
            homeJob.status = driveMode == DrivesOff ? F("ANTRIEBE_AUS") : F("STELLER_5_AUS");
            return;
        }
        if (positioning && (axis[13] < -span || axis[14] > span || axis[13] >= axis[14] ||
                           axis[12] < axis[13] || axis[12] > axis[14] ||
                           labs(axis[12] - positions[slot].steps) > span ||
                           positions[slot].reference != static_cast<unsigned long>(signature) ||
                           positions[slot].manualReference)) {
            homeJob.status = F("ZIEL_ODER_REFERENZ");
            return;
        }
        used[slot] = true;
    }

    homeJob.running = true;
    homeJob.firstStage = !positioning;
    homeJob.positioning = positioning;
    homeJob.status = positioning ? F("POSITION") : F("HOME_A4");
    for (uint8_t index = 0; index < 4; ++index) {
        const long* axis = args + 1 + index * fields;
        const uint8_t slot = axis[0];
        Motion& motion = motions[slot];
        motion = Motion{};
        motion.id = id;
        motion.slot = slot;
        motion.invert = axis[1];
        motion.targetRate = axis[2];
        motion.fineRate = axis[3];
        motion.remaining = axis[4];
        motion.span = axis[4];
        motion.ref = axis[5];
        motion.minSwitch = axis[6];
        motion.maxSwitch = axis[7];
        motion.signature = axis[8];
        motion.seekDirection = axis[9];
        motion.riseMs = axis[10];
        motion.fallMs = axis[11];
        motion.home = !positioning;
        motion.jobMember = true;
        motion.pending = true;
        if (positioning) {
            motion.target = axis[12];
            motion.minimum = axis[13];
            motion.maximum = axis[14];
        } else {
            positions[slot].reference = 0;
            positions[slot].manualReference = false;
        }
        if (positioning || index == 0) activateJobAxis(motion);
    }
}

void failPath(const __FlashStringHelper* reason) {
    stopAll(reason);
    homeJob.positionRatesReady = false;
    homeJob.status = reason;
}

void startPath(const long* args) {
    const long total = args[0];
    if (total < 1 || total > MaxPathSegments || args[1] <= 0) return;
    if (homeJob.id == static_cast<unsigned long>(args[1])) return;
    for (uint8_t i = 0; i < 4; ++i) {
        const long* axis = args + 2 + i * 15;
        if (axis[2] < 1 || axis[2] > MaxJogRate || axis[10] != 0 || axis[11] != 0) return;
    }
    startHomeAll(args + 1, true);
    if (!homeJob.running) return;
    linearPath.total = total;
    linearPath.head = linearPath.count = 0;
    linearPath.started = linearPath.received = 1;
    linearPath.deadline = millis() + LeaseMs;
    for (uint8_t i = 0; i < 4; ++i) linearPath.slots[i] = args[2 + i * 15];
}

void enqueuePathSegment(const long* args) {
    if (!linearPath.total || homeJob.id != static_cast<unsigned long>(args[0])) return;
    if (args[1] != linearPath.received || linearPath.received >= linearPath.total ||
        linearPath.count == PathCapacity) {
        failPath(F("BAHNPUFFER"));
        return;
    }
    PathSegment& segment = linearPath.queue[(linearPath.head + linearPath.count) % PathCapacity];
    for (uint8_t i = 0; i < 4; ++i) {
        const long target = args[2 + i * 2], rate = args[3 + i * 2];
        const Motion& motion = motions[linearPath.slots[i]];
        if (target < motion.minimum || target > motion.maximum || rate < 1 || rate > MaxJogRate) {
            failPath(F("ZIEL_ODER_REFERENZ"));
            return;
        }
        segment.targets[i] = target;
        segment.rates[i] = rate;
    }
    ++linearPath.count;
    ++linearPath.received;
}

void advancePath() {
    if (!linearPath.count) {
        failPath(F("BAHNPUFFER_LEER"));
        return;
    }
    const PathSegment& segment = linearPath.queue[linearPath.head];
    for (uint8_t i = 0; i < 4; ++i) {
        const Motion& motion = motions[linearPath.slots[i]];
        if (labs(segment.targets[i] - positions[motion.slot].steps) > motion.span) {
            failPath(F("MESSWEG"));
            return;
        }
    }
    linearPath.head = (linearPath.head + 1) % PathCapacity;
    --linearPath.count;
    ++linearPath.started;
    for (uint8_t i = 0; i < 4; ++i) {
        Motion& motion = motions[linearPath.slots[i]];
        motion.target = segment.targets[i];
        motion.targetRate = segment.rates[i];
        motion.remaining = motion.span;
        motion.homeComplete = false;
        activateJobAxis(motion);
    }
}

void updateHomeJob() {
    if (!homeJob.running) return;
    if (linearPath.total && static_cast<long>(millis() - linearPath.deadline) >= 0) {
        failPath(F("ZEITUEBERWACHUNG"));
        return;
    }
    bool allComplete = true;
    const __FlashStringHelper* failure = nullptr;
    for (const Motion& motion : motions) {
        if (!motion.jobMember || motion.id != homeJob.id) continue;
        if (motion.pending) continue;
        if (motion.direction) {
            allComplete = false;
        } else if (!motion.homeComplete && failure == nullptr) {
            failure = motion.status;
            if (motion.blockedSwitch) {
                homeJob.blockedSlot = motion.slot;
                homeJob.blockedSwitch = motion.blockedSwitch;
            }
        }
    }
    if (failure != nullptr) {
        for (Motion& motion : motions) {
            if (motion.jobMember && motion.id == homeJob.id) {
                positions[motion.slot].reference = 0;
                positions[motion.slot].manualReference = false;
                motion.pending = false;
                if (motion.direction || motion.homeComplete) {
                    stop(motion, F("JOB_ABBRUCH"));
                }
            }
        }
        linearPath.total = 0;
        homeJob.running = false;
        homeJob.status = failure;
    } else if (allComplete && homeJob.firstStage) {
        homeJob.firstStage = false;
        homeJob.status = F("HOME_A1_A3");
        for (Motion& motion : motions) {
            if (motion.jobMember && motion.id == homeJob.id && motion.pending) activateJobAxis(motion);
        }
    } else if (allComplete && linearPath.total && linearPath.started < linearPath.total) {
        advancePath();
    } else if (allComplete) {
        homeJob.positionRatesReady = homeJob.positioning && !linearPath.total;
        linearPath.total = 0;
        homeJob.running = false;
        homeJob.status = F("DONE");
    }
}

void view(uint8_t slot, char version) {
    Motion& motion = motions[slot];
    Serial.print(F("RC2_VIEW/"));
    Serial.write(version);
    Serial.write(' ');
    Serial.print(slot);
    Serial.write(' ');
    Serial.print(positions[slot].steps);
    Serial.write(' ');
    Serial.print(positions[slot].reference);
    Serial.write(' ');
    Serial.print(motion.status ? motion.status : F("ANTRIEBE_AUS"));
    Serial.write(' ');
    for (uint8_t i = 0; i < 9; ++i) Serial.write(digitalRead(EndstopPins[i]) ? '1' : '0');
    Serial.write(' ');
    for (uint8_t pin : Outputs) Serial.write(digitalRead(pin) ? '1' : '0');
    if (version != '1') {
        Serial.write(' ');
        Serial.write(version >= '3' ? '0' + driveMode : (driveMode == DrivesOff ? '0' : '1'));
    }
    if (version >= '9') {
        Serial.write(' ');
        Serial.print(homeJob.id);
        Serial.write(' ');
        Serial.print(homeJob.status ? homeJob.status : F("IDLE"));
        if (version >= 'A' && homeJob.blockedSlot >= 0) {
            Serial.write(':');
            Serial.print(static_cast<int>(homeJob.blockedSlot));
            Serial.write(':');
            Serial.print(static_cast<int>(homeJob.blockedSwitch));
        }
        if (version == 'C') {
            Serial.write(' ');
            Serial.print(linearPath.total ? linearPath.started : 0);
        }
    }
    if (version >= '8' && !manualMotionActive()) {
        if (version >= 'A') {
            for (const Position& position : positions) {
                Serial.write(' ');
                Serial.print(position.steps);
                Serial.write(' ');
                Serial.print(position.reference);
            }
        }
        printMeasurements();
        if (version >= 'B' && homeJob.positionRatesReady) {
            for (const Motion& axis : motions) {
                unsigned long rate = 0;
                if (axis.jobMember && axis.id == homeJob.id && axis.positioningDurationMs) {
                    rate = (axis.span - axis.remaining) * 1000UL / axis.positioningDurationMs;
                }
                Serial.write(' ');
                Serial.print(rate);
            }
        }
    }
    Serial.println();
}
}  // namespace

void setupManual() {
    homeJob.status = F("IDLE");
    for (uint8_t slot = 0; slot < AxisCount; ++slot) {
        const Driver& driver = Drivers[slot];
        digitalWrite(driver.enable, HIGH);
        pinMode(driver.enable, OUTPUT);
        digitalWrite(driver.step, LOW);
        pinMode(driver.step, OUTPUT);
        digitalWrite(driver.direction, LOW);
        pinMode(driver.direction, OUTPUT);
        motions[slot].status = F("ANTRIEBE_AUS");
    }
}

void updateMotion() {
    for (Motion& motion : motions) {
        if (!motion.direction) continue;
        if (static_cast<long>(millis() - motion.deadline) >= 0) {
            stop(motion, F("ZEITUEBERWACHUNG"));
            continue;
        }
        Position& position = positions[motion.slot];
        if (motion.jobMember && !motion.home && position.steps == motion.target) {
            motion.homeComplete = true;
            const unsigned long elapsed = millis() - motion.positioningStartedAt;
            motion.positioningDurationMs = elapsed ? elapsed : 1;
            stop(motion, F("POSITION_OK"));
            continue;
        }
        const bool referenceActive = active(motion.ref);
        const unsigned long now = millis();

        if (motion.home && (motion.homePhase == HomeInitialBackoff || motion.homePhase == HomeRelease)) {
            if (referenceActive) {
                motion.switchSince = 0;
            } else {
                if (motion.switchSince == 0) motion.switchSince = now | 1UL;
                if (static_cast<long>(now - motion.switchSince) >= 5) {
                    motion.switchSince = 0;
                    motion.remaining = motion.span;
                    if (motion.homePhase == HomeInitialBackoff) {
                        motion.homePhase = HomeFastSeek;
                        motion.status = F("FAEHRT");
                    } else {
                        motion.homePhase = HomeFineSeek;
                        motion.targetRate = motion.fineRate;
                        motion.status = F("REFERENZ_FEIN");
                    }
                    setDirection(motion, motion.seekDirection);
                }
                continue;
            }
        }

        if (motion.home && (motion.homePhase == HomeFastSeek || motion.homePhase == HomeFineSeek) &&
            referenceActive) {
            if (motion.switchSince == 0) motion.switchSince = now | 1UL;
            if (static_cast<long>(now - motion.switchSince) < 5) continue;
            motion.switchSince = 0;
            if (motion.homePhase == HomeFastSeek) {
                motion.homePhase = HomeRelease;
                motion.remaining = motion.span;
                motion.status = F("FREIFAHREN");
                setDirection(motion, -motion.seekDirection);
            } else {
                position.steps = 0;
                position.reference = motion.signature;
                motion.homeComplete = true;
                stop(motion, F("REFERENZ_OK"));
            }
            continue;
        }
        motion.switchSince = 0;
        const int8_t limitSwitch = motion.direction < 0 ? motion.minSwitch : motion.maxSwitch;
        // A shared reference/limit input must have the same sample in both checks.
        const bool limitActive = limitSwitch == motion.ref ? referenceActive : active(limitSwitch);
        if (limitActive ||
            (!motion.home && motion.direction == motion.seekDirection && referenceActive)) {
            motion.blockedSwitch = limitActive ? limitSwitch : motion.ref;
            stop(motion, F("ENDSCHALTER"));
            continue;
        }
        const long next = position.steps + motion.direction;
        if (!motion.home && ((motion.direction < 0 && next < motion.minimum) ||
                            (motion.direction > 0 && next > motion.maximum))) {
            stop(motion, F("SOFTWAREGRENZE"));
            continue;
        }
        if (motion.remaining == 0 || next < -2 * TravelLimit || next > 2 * TravelLimit) {
            stop(motion, F("MESSWEG"));
            continue;
        }
        long distance = motion.remaining;
        if (!motion.home) {
            const long toLimit = motion.direction > 0
                ? motion.maximum - position.steps : position.steps - motion.minimum;
            if (toLimit < distance) distance = toLimit;
            if (motion.jobMember) {
                const long toTarget = labs(motion.target - position.steps);
                if (toTarget < distance) distance = toTarget;
            }
        }
        if (!updateRamp(motion, distance) || micros() - motion.lastStep < motion.interval) continue;
        const Driver& driver = Drivers[motion.slot];
        motion.lastStep = micros();
        digitalWrite(driver.step, HIGH);
        delayMicroseconds(5);
        digitalWrite(driver.step, LOW);
        position.steps = next;
        --motion.remaining;
    }
    updateHomeJob();
}

bool manualMotionActive() {
    return anyMotionActive();
}

bool handleManual(char* line) {
    if (strncmp(line, "RC2_", 4) != 0 || strchr(line, '?')) return false;
    const char* command = strtok(line, " ");
    if (strcmp(command, "RC2_STOP") == 0) {
        stopAll(F("STOPP"));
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
        if (readArguments(args, 1)) {
            for (Motion& motion : motions) {
                if (!motion.direction || motion.home || motion.id != static_cast<unsigned long>(args[0])) continue;
                if (motion.fallMs) {
                    motion.braking = true;
                    motion.deadline = millis() + LeaseMs;
                    motion.status = F("BREMST");
                } else {
                    stop(motion, F("STOPP"));
                }
                break;
            }
        }
    } else if (strcmp(command, "RC2_RAMP") == 0) {
        long args[16];
        if (readArguments(args, 16)) startMotion(args, args[14], args[15]);
        else stopAll(F("PARAMETER"));
    } else if (strcmp(command, "RC2_RUN") == 0) {
        long args[14];
        if (readArguments(args, 14)) {
            startMotion(args);
        } else {
            stopAll(F("PARAMETER"));
        }
    } else if (strcmp(command, "RC2_HOMESTAGED") == 0) {
        long args[49];
        if (readArguments(args, 49)) startHomeAll(args);
    } else if (strcmp(command, "RC2_KEEP") == 0) {
        long args[1];
        if (readArguments(args, 1)) keepJob(args[0]);
    } else if (strcmp(command, "RC2_MOVEALL") == 0) {
        long args[61];
        if (readArguments(args, 61)) startHomeAll(args, true);
        else {
            stopAll(F("PARAMETER"));
            homeJob.positionRatesReady = false;
            homeJob.status = F("PARAMETER");
        }
    } else if (strcmp(command, "RC2_PATH") == 0) {
        long args[62];
        if (readArguments(args, 62)) startPath(args);
    } else if (strcmp(command, "RC2_SEG") == 0) {
        long args[10];
        if (readArguments(args, 10)) enqueuePathSegment(args);
    } else if (strcmp(command, "RC2_VIEW") == 0 || strcmp(command, "RC2_VIEW2") == 0 ||
               strcmp(command, "RC2_VIEW3") == 0 || strcmp(command, "RC2_VIEW4") == 0 ||
               strcmp(command, "RC2_VIEW5") == 0 || strcmp(command, "RC2_VIEW6") == 0 ||
               strcmp(command, "RC2_VIEW7") == 0 || strcmp(command, "RC2_VIEW8") == 0 ||
               strcmp(command, "RC2_VIEW9") == 0 || strcmp(command, "RC2_VIEWA") == 0 ||
               strcmp(command, "RC2_VIEWB") == 0 || strcmp(command, "RC2_VIEWC") == 0) {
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
