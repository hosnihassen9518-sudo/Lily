#include "../include/light_control.h"
#include <assert.h>

int main() {
  static_assert(hasMusic == (LILY_PROFILE == 3), "music profile");
  static_assert(hasEffects == (LILY_PROFILE != 1), "RGB profiles");
  LightPad pad;
  auto tap = [&](uint32_t t) {
    assert(pad.update(true, t) == Gesture::None);
    return pad.update(false, t + 60);
  };
  if (hasEffects) {
    assert(tap(0) == Gesture::None);
    assert(pad.update(false, 380) == Gesture::Toggle);
    tap(500);
    tap(700);
    assert(pad.update(false, 1080) == Gesture::Color);
    tap(1200);
    tap(1400);
    assert(tap(1600) == Gesture::Effect);
  } else {
    assert(tap(0) == Gesture::Toggle);
  }
  pad.update(true, 2000);
  assert(pad.update(true, 2599) == Gesture::None);
  assert(pad.update(true, 2600) == Gesture::Dim);
  assert(pad.update(true, 2900) == Gesture::Dim);
  assert(pad.update(false, 3000) == Gesture::None);
  assert(pad.update(false, 3400) == Gesture::None);
  assert(intensity(75, 1, 2000) == 75);
  assert(intensity(75, 1, 0) < 10);
  assert(intensity(75, 0, 0) == 75);
}
