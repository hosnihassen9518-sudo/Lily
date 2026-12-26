#pragma once
#include <stdint.h>

#ifndef LILY_PROFILE
#define LILY_PROFILE 0
#endif
static_assert(LILY_PROFILE >= 0 && LILY_PROFILE <= 3, "Unknown Lily profile");
constexpr bool hasRgb = LILY_PROFILE != 1;
constexpr bool hasMusic = LILY_PROFILE == 0 || LILY_PROFILE == 3;
constexpr bool hasEffects = LILY_PROFILE >= 2;

enum class Gesture { None, Toggle, Dim, Color, Effect };

struct LightPad {
  bool down = false, held = false;
  unsigned taps = 0;
  uint32_t since = 0, released = 0;

  Gesture update(bool active, uint32_t now) {
    if (active && !down) {
      down = true;
      held = false;
      since = now;
    }
    if (active && now - since >= (held ? 300u : 600u)) {
      held = true;
      since = now;
      taps = 0;
      return Gesture::Dim;
    }
    if (!active && down) {
      down = false;
      if (held) return Gesture::None;
      released = now;
      if (!hasEffects) return Gesture::Toggle;
      if (++taps == 3) {
        taps = 0;
        return Gesture::Effect;
      }
    }
    if (!active && taps && now - released >= 320) {
      const auto result = taps == 1 ? Gesture::Toggle : Gesture::Color;
      taps = 0;
      return result;
    }
    return Gesture::None;
  }
};

inline unsigned intensity(unsigned brightness, unsigned mode, uint32_t elapsed) {
  if (mode != 1) return brightness;
  unsigned phase = elapsed % 4000;
  return brightness * (200 + (phase < 2000 ? phase : 4000 - phase)) / 2200;
}
