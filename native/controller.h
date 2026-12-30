#pragma once
#include <stdint.h>
// One call per 5 ms tick. raw persists until fresh=1. Positive yaw points left.
typedef struct {
    const uint8_t (*raw)[188];
    int fresh, left_ticks, right_ticks;
    float dt, yaw_rad_s, target_m_s, ticks_per_m, track_m, lookahead_m;
} Input;
typedef struct {
    float left_pwm, right_pwm; // signed, -8000..8000
    float angle_rad;           // positive right, for display
    int stop;
} Output;
void control(const Input *in, Output *out);
