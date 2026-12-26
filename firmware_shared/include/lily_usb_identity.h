#pragma once

// ESP32-S3 dev boards can expose both a UART bridge and native USB.
#if defined(CONFIG_IDF_TARGET_ESP32S3) && ARDUINO_USB_MODE && !ARDUINO_USB_CDC_ON_BOOT
#include <HWCDC.h>
#endif

inline void beginLilyUsbIdentity() {
#if defined(CONFIG_IDF_TARGET_ESP32S3) && ARDUINO_USB_MODE && !ARDUINO_USB_CDC_ON_BOOT
  USBSerial.begin(115200);
#endif
}

inline void pollLilyIdentityPort(Stream& port, unsigned int& matched) {
  constexpr char request[] = "LILY?\n";
  while (port.available() > 0) {
    const char byte = static_cast<char>(port.read());
    if (byte == request[matched]) {
      if (++matched == sizeof(request) - 1) {
        port.printf("Lily identity: serial=%s\n", DEVICE_SERIAL);
        matched = 0;
      }
    } else {
      matched = byte == request[0] ? 1 : 0;
    }
  }
}

inline void pollLilyUsbIdentity() {
  static unsigned int serialMatch = 0;
  pollLilyIdentityPort(Serial, serialMatch);
#if defined(CONFIG_IDF_TARGET_ESP32S3) && ARDUINO_USB_MODE && !ARDUINO_USB_CDC_ON_BOOT
  static unsigned int usbMatch = 0;
  pollLilyIdentityPort(USBSerial, usbMatch);
#endif
}
