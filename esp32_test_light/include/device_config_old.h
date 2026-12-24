#pragma once

// Lily V0.6.1 - simple LED integration test.
// Copy this file to device_config.h and customize it for the test board.

#define DEVICE_SERIAL       "Lily-00001"
#define DEVICE_SECRET       "aaaaaaaaaaaaaaaa"

#define BACKEND_HOST        "192.168.1.104"
#define BACKEND_PORT        6100

#define MQTT_HOST           "192.168.1.104"
#define MQTT_PORT           1883

#define FIRMWARE_VERSION    "0.7.1-test-light-ble"

#define DEVICE_TYPE_KEY     "test_light"
#define DEVICE_TYPE_AP_TAG  "TEST-LIGHT"
#define DEVICE_TYPE_NAME    "Lily Test Light"

// GPIO18 -> 330 ohm resistor -> LED anode (+)
// LED cathode (-) -> GND
#define LED_PIN             37
