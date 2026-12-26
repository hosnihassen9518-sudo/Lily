# Lily Rev N · XIAO ESP32-C3

Use the matching inventory model and PlatformIO environment. These are separate from the S3 USB installer and the older C3 breadboard pinout.

| Product | Environment | Light pad | Music pad |
| --- | --- | --- | --- |
| Lily Light (White) | lily_light | Tap, hold | Disabled |
| Lily RGB Light | lily_rgb_light | Tap, hold, double and triple tap | Disabled |
| Lily Sound and Light | lily_sound_light | All light gestures | Tap to play or stop the stored MP3 |

Tap toggles power. Hold for 600 ms to dim in ten-point steps every 300 ms, wrapping to full at the low end. On color models, leave less than 320 ms between taps. Double tap cycles warm white, red, green, blue, purple and white, returning to solid. Triple tap cycles solid, breathe and rainbow. Rainbow generates its own colors. Breathe scales the chosen color. Touch works without a network after startup.

## Wiring and build

Based on the Rev N assembly notes. J5 uses five addressable GRB 800 kHz pixels on GPIO10 by default. Change LED_COUNT in the factory header for a different strip length. J6 and J7 use active-high momentary TTP223 modules on GPIO3 and GPIO4. MAX98357A BCLK, LRC and DIN use GPIO6, GPIO7 and GPIO21. Use USB CDC for diagnostics.

1. Run the updated backend with model seeding enabled. Create an inventory entry for the selected Rev N model. Keep the generated identity private. Save its header as esp32_device/include/device_config.h.
2. From the repository root run `pio run -d esp32_device -e lily_rgb_light` (substitute the desired environment). Check size and board identity before uploading. Disconnect carrier power before connecting XIAO USB. Use the same command with `-t upload` for the correct USB port. Use a fresh board or back up user data before changing partitions.
3. Pair through the existing BLE / Wi-Fi flow with the updated Flutter app. Check MQTT state after a tap, change brightness, and test a scheduled action after clock sync. Check each RGB mode from the app and by touch. Test music play/stop with a small local MP3 on the sound model.

The 4 MiB layout reserves 3 MiB for the app and 896 KiB for LittleFS. The C3 needs free staging space alongside the current track. It cannot stream catalog tracks. Use a short MP3 that fits. The existing ESP32-S3 browser flash packages are incompatible with this layout.

The optional light field `animation` accepts `solid`, `breathe` or `rainbow`. It travels in the MQTT light payload or schedule action.light. Omitting it preserves the current mode. Example schedule action:

```json
{"light":{"enabled":true,"brightness":35,"r":255,"g":120,"b":40,"animation":"breathe"}}
```

For host gesture tests, compile tests/light_control_test.cpp with LILY_PROFILE set to 1, 2 and 3 in turn. Run each executable.
