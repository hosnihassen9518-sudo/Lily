#pragma once

#include <stdint.h>

// TTP223B in active-high momentary mode. Count one press until the pad is released.
class TouchPress {
public:
  void begin(bool active, uint32_t now) {
    rawActive = stableActive = active;
    changedAt = now;
  }

  bool update(bool active, uint32_t now) {
    if (active != rawActive) {
      rawActive = active;
      changedAt = now;
    }
    if (rawActive == stableActive || now - changedAt < 35) return false;
    stableActive = rawActive;
    return stableActive;
  }

  bool active() const { return stableActive; }

private:
  bool rawActive = false;
  bool stableActive = false;
  uint32_t changedAt = 0;
};
