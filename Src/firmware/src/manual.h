#pragma once

#include <Arduino.h>

void setupManual();
void updateMotion();
bool manualMotionActive();
bool handleManual(char* line);
