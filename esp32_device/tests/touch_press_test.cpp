#include "touch_press.h"

#include <cassert>
#include <cstdint>

int main() {
  TouchPress button;
  button.begin(false, 0);

  assert(!button.update(true, 10));
  assert(!button.update(false, 20));
  assert(!button.update(true, 30));
  assert(!button.update(true, 64));
  assert(button.update(true, 65));
  assert(!button.update(true, 1000));

  assert(!button.update(false, 1010));
  assert(!button.update(true, 1020)); // A brief release cannot rearm the button.
  assert(!button.update(true, 1060));
  assert(!button.update(false, 1100));
  assert(!button.update(false, 1135));
  assert(!button.update(true, 1200));
  assert(button.update(true, 1235));

  TouchPress heldAtBoot;
  heldAtBoot.begin(true, 0);
  assert(!heldAtBoot.update(true, 100));
  assert(!heldAtBoot.update(false, 200));
  assert(!heldAtBoot.update(false, 235));
  assert(!heldAtBoot.update(true, 300));
  assert(heldAtBoot.update(true, 335));

  TouchPress wraps;
  wraps.begin(false, UINT32_MAX - 100);
  assert(!wraps.update(true, UINT32_MAX - 10));
  assert(wraps.update(true, 24));
}
