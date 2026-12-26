#pragma once

#include <sdkconfig.h>
#include "lily_factory_config.h"

#if defined(ARDUINO_XIAO_ESP32C6)
#ifndef XIAO_C6_RGB_PIN
#define XIAO_C6_RGB_PIN 2
#endif
#ifndef XIAO_C6_I2S_BCLK_PIN
#define XIAO_C6_I2S_BCLK_PIN 22
#endif
#ifndef XIAO_C6_I2S_LRC_PIN
#define XIAO_C6_I2S_LRC_PIN 23
#endif
#ifndef XIAO_C6_I2S_DOUT_PIN
#define XIAO_C6_I2S_DOUT_PIN 18
#endif
#ifndef XIAO_C6_LIGHT_TOUCH_PIN
#define XIAO_C6_LIGHT_TOUCH_PIN 21
#endif
#ifndef XIAO_C6_MUSIC_TOUCH_PIN
#define XIAO_C6_MUSIC_TOUCH_PIN 0
#endif

namespace board {
constexpr int rgb = XIAO_C6_RGB_PIN;
constexpr int i2sBclk = XIAO_C6_I2S_BCLK_PIN;
constexpr int i2sLrc = XIAO_C6_I2S_LRC_PIN;
constexpr int i2sDout = XIAO_C6_I2S_DOUT_PIN;
constexpr int lightTouch = XIAO_C6_LIGHT_TOUCH_PIN;
constexpr int musicTouch = XIAO_C6_MUSIC_TOUCH_PIN;
}

#elif defined(CONFIG_IDF_TARGET_ESP32C3)
// Keep XIAO wiring independent of the S3 pins in existing factory headers.
#ifndef XIAO_RGB_PIN
#define XIAO_RGB_PIN 4
#endif
#ifndef XIAO_I2S_BCLK_PIN
#define XIAO_I2S_BCLK_PIN 6
#endif
#ifndef XIAO_I2S_LRC_PIN
#define XIAO_I2S_LRC_PIN 7
#endif
#ifndef XIAO_I2S_DOUT_PIN
#define XIAO_I2S_DOUT_PIN 10
#endif
#ifndef XIAO_LIGHT_TOUCH_PIN
#define XIAO_LIGHT_TOUCH_PIN 3
#endif
#ifndef XIAO_MUSIC_TOUCH_PIN
#define XIAO_MUSIC_TOUCH_PIN 5
#endif

namespace board {
constexpr int rgb = XIAO_RGB_PIN;
constexpr int i2sBclk = XIAO_I2S_BCLK_PIN;
constexpr int i2sLrc = XIAO_I2S_LRC_PIN;
constexpr int i2sDout = XIAO_I2S_DOUT_PIN;
constexpr int lightTouch = XIAO_LIGHT_TOUCH_PIN;
constexpr int musicTouch = XIAO_MUSIC_TOUCH_PIN;
}
#else
#ifndef LIGHT_TOUCH_PIN
#define LIGHT_TOUCH_PIN 5
#endif
#ifndef MUSIC_TOUCH_PIN
#define MUSIC_TOUCH_PIN 6
#endif

namespace board {
#if defined(LILY_V2) && !defined(LILY_V2_CONFIG)
constexpr int rgb = 18;
constexpr int i2sBclk = 10;
constexpr int i2sLrc = 40;
constexpr int i2sDout = 15;
#else
constexpr int rgb = RGB_PIN;
constexpr int i2sBclk = I2S_BCLK_PIN;
constexpr int i2sLrc = I2S_LRC_PIN;
constexpr int i2sDout = I2S_DOUT_PIN;
#endif
constexpr int lightTouch = LIGHT_TOUCH_PIN;
constexpr int musicTouch = MUSIC_TOUCH_PIN;
}
#endif
