#pragma once

// Native USB can reconnect after reset, after the one-time boot line has been sent.
#if defined(ARDUINO_XIAO_ESP32C3) || defined(ARDUINO_XIAO_ESP32C6)
inline void pollLilyUsbIdentity() {
  constexpr char request[] = "LILY?\n";
  static unsigned int matched = 0;
  while (Serial.available()) {
    const char byte = static_cast<char>(Serial.read());
    if (byte == request[matched]) {
      if (++matched == sizeof(request) - 1) {
        Serial.printf("Lily identity: serial=%s\n", DEVICE_SERIAL);
        matched = 0;
      }
    } else {
      matched = byte == request[0] ? 1 : 0;
    }
  }
}
#endif
