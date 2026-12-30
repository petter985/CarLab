#pragma once
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdbool.h>
#include "zf_device_mt9v03x.h"
#include "camer.h"
#include "image.h"
#include "function.h"
#define ips200_show_gray_image(...) ((void)0)
#define ips200_draw_point(...) ((void)0)
typedef int pwm_channel_enum, gpio_pin_enum;
#define TC_CH07_ENCODER 0
#define TC_CH27_ENCODER 0
#define TC_CH20_ENCODER 1
#ifdef POINT_VISION
#define TCPWM_CH30_P10_2 0
#define TCPWM_CH24_P09_0 1
#define P10_3 0
#define P09_1 1
#define __DMB() ((void)0)
#define ips200_show_string(...) ((void)0)
#define ips200_show_rgb565_image(...) ((void)0)
#define system_delay_ms(ms) ((void)0)
extern float lab_yaw;
#define imu660rb_init() 0
#define imu660rb_get_gyro() ((void)0)
#define imu660rb_gyro_z 0
#define imu660rb_gyro_transition(raw) (lab_yaw*57.2957795f)
#else
#define TCPWM_CH24_P09_0 0
#define TCPWM_CH30_P10_2 1
#define P09_1 0
#define P10_3 1
#endif
#define gpio_init(...) ((void)0)
#define pwm_init(...) ((void)0)
#define encoder_dir_init(...) ((void)0)
#define encoder_clear_count(...) ((void)0)
extern int enc[2], lab_pwm[2], direction[2];
extern uint8 start;
#define encoder_get_count(i) (enc[i])
#define pwm_set_duty(i,v) (lab_pwm[i]=(v))
#define gpio_set_level(i,v) (direction[i]=(v))
#include "pid.h"
#include "motor.h"

