#include <Arduino.h>
#include <Wire.h>
#include "measurements.h"

namespace {
constexpr uint8_t SupplyAddress = 0x40;
constexpr uint8_t FirstTemperatureAddress = 0x18;
constexpr uint8_t TemperatureCount = 5;
constexpr unsigned long SampleInterval = 100;
constexpr unsigned long MaxAge = 3000;

struct Reading {
    bool valid = false;
    long value = 0;
    unsigned long sampledAt = 0;
};
Reading voltage;
Reading temperatures[TemperatureCount];
uint8_t channel = 0;
unsigned long lastSample = 0;

bool readRegister(uint8_t address, uint8_t index, uint16_t& value) {
    Wire.beginTransmission(address);
    Wire.write(index);
    if (Wire.endTransmission(false) != 0 || Wire.requestFrom(address, uint8_t(2)) != 2) return false;
    value = static_cast<uint16_t>(Wire.read()) << 8;
    value |= Wire.read();
    return true;
}

bool readVoltage(long& measured) {
    uint16_t manufacturer, model, raw;
    if (!readRegister(SupplyAddress, 0xFE, manufacturer) || manufacturer != 0x5449 ||
        !readRegister(SupplyAddress, 0xFF, model) || (model & 0xFFF0) != 0x2260 ||
        !readRegister(SupplyAddress, 0x02, raw)) return false;
    measured = (raw * 5L + 2) / 4;
    return measured <= 36000;
}

bool readTemperature(uint8_t address, long& measured) {
    uint16_t manufacturer, model, raw;
    if (!readRegister(address, 0x06, manufacturer) || manufacturer != 0x0054 ||
        !readRegister(address, 0x07, model) || (model >> 8) != 0x04 ||
        !readRegister(address, 0x05, raw)) return false;
    long count = raw & 0x0FFF;
    if (raw & 0x1000) count -= 4096;
    measured = count * 25L / 4;
    return measured >= -4000 && measured <= 12500;
}

void printReading(const Reading& reading, unsigned long now) {
    Serial.write(' ');
    if (reading.valid && now - reading.sampledAt <= MaxAge) Serial.print(reading.value);
    else Serial.write('-');
}
}  // namespace

void setupMeasurements() {
    Wire.begin();
    Wire.setWireTimeout(1500, true);
}

void updateMeasurements() {
    const unsigned long now = millis();
    if (now - lastSample < SampleInterval) return;
    lastSample = now;
    if (channel == TemperatureCount) {
        voltage.valid = readVoltage(voltage.value);
        voltage.sampledAt = now;
        channel = 0;
    } else {
        Reading& temperature = temperatures[channel];
        temperature.valid = readTemperature(FirstTemperatureAddress + channel, temperature.value);
        temperature.sampledAt = now;
        ++channel;
    }
}

void printMeasurements() {
    const unsigned long now = millis();
    printReading(voltage, now);
    for (const Reading& temperature : temperatures) printReading(temperature, now);
}
