# Lily ESP32 Firmware

PlatformIO / Arduino firmware for the Lily audio light on ESP32-S3 and Seeed Studio XIAO ESP32-C3.

## Implemented

- Factory serial + factory device secret
- Wi-Fi setup AP
- Local `/info` endpoint
- Secure `/provision` endpoint
- Short-lived account pairing token support
- Backend activation
- Persistent home Wi-Fi credentials
- MQTT connection
- MQTT Last Will offline state
- Retained online state
- Heartbeat every 30 seconds
- RGB LED control
- MP3 play/stop/volume
- Two TTP223B touch buttons for local light and music control
- LittleFS MP3 storage
- One-audio-only replacement flow
- Temporary upload file
- SHA-256 validation
- MQTT state reporting
- Schedule JSON persistence
- Local NTP schedule execution
- Europe/Paris DST-aware timekeeping
- Duplicate-run protection per schedule/minute
- Reserved microphone pin definitions

## Required hardware

- ESP32-S3 with 16 MB flash or Seeed Studio XIAO ESP32-C3 with 4 MB flash
- WS2812/NeoPixel-compatible RGB LED
- I2S amplifier such as MAX98357A
- Speaker
- Two TTP223B modules in active-high momentary mode
- I2S microphone later, e.g. INMP441

### Touch buttons and XIAO wiring

Power each TTP223B from **3V3** and connect its **GND** to the board ground. Use the module's active-high, momentary configuration (TOG and AHLB both low on the TTP223B). Leave both pads untouched while they calibrate at power-up.

The firmware uses the following reference wiring. Check it against your PCB before connecting the modules.

| Signal | XIAO ESP32-C3 pin | ESP32-S3 default GPIO |
| --- | --- | --- |
| RGB data | D2 / GPIO4 | GPIO4 |
| MAX98357A BCLK | D4 / GPIO6 | GPIO12 |
| MAX98357A LRC / WS | D5 / GPIO7 | GPIO13 |
| ESP32 I2S out to MAX98357A DIN | D10 / GPIO10 | GPIO14 |
| Light touch OUT | D1 / GPIO3 | GPIO5 |
| Music touch OUT | D3 / GPIO5 | GPIO6 |

Use the `XIAO_*_PIN` macros from `include/board_pins.h` in your `device_config.h` for alternate XIAO wiring. On the S3, set `LIGHT_TOUCH_PIN` and `MUSIC_TOUCH_PIN` there if your PCB uses other GPIOs. Keep XIAO strapping pins D0, D8, and D9 free of touch outputs.

A touch toggles the light using its current color and brightness, or starts or stops the MP3 already stored on the device. Both pads work without Wi-Fi or the Lily server. When the MQTT connection returns, Lily reports the current state and the mobile app shows it on its next refresh. The app normally refreshes every 15 seconds while the home or device screen is open.

## Create factory device config

Copy:

```text
include/device_config.example.h
```

to:

```text
include/device_config.h
```

Then change:

```cpp
#define DEVICE_SERIAL "LILY-000001"
#define DEVICE_SECRET "..."
#define BACKEND_HOST "192.168.1.50"
#define MQTT_HOST "192.168.1.50"
```

For a device managed by the mobile app, use the device configuration exported by the admin portal. It includes the matching serial, secret, and server and device keys required for online operation.

## Build

Install VS Code + PlatformIO, then open `esp32_device/`.

Build for the XIAO ESP32-C3:

```sh
pio run -e seeed_xiao_esp32c3
pio run -e seeed_xiao_esp32c3 -t upload
```

Build for the existing ESP32-S3 target:

```sh
pio run -e esp32-s3-devkitc-1
```

The XIAO's 4 MB flash layout provides about 1.875 MiB for LittleFS. Leave room for both the current MP3 and the temporary replacement file when uploading new music.

## Local provisioning API

### GET /info

Returns device identity and setup state.

### POST /provision

```json
{
  "ssid": "HomeWiFi",
  "password": "password",
  "pairing_token": "short-lived-backend-token"
}
```

The ESP32 then joins the home network and calls:

```text
POST /api/v1/devices/activate
```

using:

- factory serial
- factory secret
- pairing token
- firmware version

The backend atomically associates the factory device with that user's account.

## MP3 upload

Mobile sends multipart POST to:

```text
POST /audio
```

with:

- `file`: MP3 bytes
- `sha256`: checksum supplied by the server catalog

Firmware writes `/upload.tmp`, verifies SHA-256, then replaces `/current.mp3`.

## MQTT

Subscribe:

```text
devices/<SERIAL>/command
devices/<SERIAL>/schedule
```

Publish:

```text
devices/<SERIAL>/status
devices/<SERIAL>/heartbeat
devices/<SERIAL>/state
```

## Scheduling

The ESP32 synchronizes time over NTP and applies the Europe/Paris timezone including daylight-saving transitions. Schedules received over MQTT are persisted in LittleFS and executed locally, so the mobile app does not need to remain open.

If a future hardware version needs schedules to survive long internet outages and full power loss without NTP access, an RTC can be added later without changing the backend/mobile schedule format.

## Device lifecycle and session policy

See [0.8.0 provisioning, login duration, Wi-Fi changes, and account reset](../docs/device-lifecycle-and-session-policy.md).
