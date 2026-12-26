# Admin Portal

React/Vite administration interface for Lily Device Platform.

## Features

- Administrator login
- Dashboard counters
- Automatic online/offline device refresh
- Device inventory
- Add factory device with serial + device secret
- Disable / re-enable device
- Delete unneeded device
- User management
- Disable / re-enable users
- Music library
- Upload MP3 files
- Hide / publish music
- Delete MP3 and database record
- Responsive layout

## Requirements

- Node.js 20+ recommended
- Lily FastAPI backend running on port 6100

## Start on Windows

```powershell
cd admin_portal
copy .env.example .env
npm install
npm run dev
```

Open the Vite URL, normally:

```text
http://localhost:5173
```

## API address

The default API is:

```text
http://127.0.0.1:6100/api/v1
```

To use another backend address, edit `.env`:

```text
VITE_API_BASE_URL=http://192.168.1.20:6100/api/v1
```

Use the Nginx proxy for same-origin browser requests in the production portal.
The Docker production build uses the relative `/api/v1` address on its own origin.

## Default development administrator

Unless changed in `backend/.env`:

```text
admin@example.com
ChangeThisAdminPassword!
```

## Device lifecycle and session policy

See [0.8.0 provisioning, login duration, Wi-Fi changes, and account reset](../docs/device-lifecycle-and-session-policy.md).

## Version 0.9.0 access control

See [../docs/access-control.md](../docs/access-control.md) for RBAC, sessions, API access, rate limits and upgrade instructions.

## Firmware library and USB flashing

Open **Firmware Library** to manage the programs shared by products. The
initial library includes **Normal Light**, **Light + Schedule**, **RGB Light**,
and **Light + Music**. The first two use the regular GPIO output from
`esp32_test_light`, with scheduling off or on respectively. Each bundled
program's source can be downloaded from its library entry. Assign a program in
**Products** when creating a product or editing a compatible existing product.
For example, Bear and Rabbit can both select Light + Music while a gaming light
selects RGB Light. Use a product's **Flash over USB** action for a blank or
existing board. USB access requires desktop Chrome or Edge.

### USB flashing workflow

Choose a firmware program before connecting a board. Search by program name,
feature, firmware key, or source file. The program shows its required wiring
and compatible boards. For new inventory, select a product of the matching
type. The selection applies to this flash session.

The portal detects the chip, flash size, MAC and flash contents. Supported
profiles are **ESP32-S3 N16R8**, **Seeed Studio XIAO ESP32-C3**, **Seeed Studio
XIAO ESP32-C6**, and **ESP32-C3 SuperMini**. Both C3 profiles report the same
chip and flash size, so confirm the physical model before proceeding. The C3
SuperMini build uses the same GPIO numbers as the XIAO C3 profile.

Use **Deploy firmware** to keep an existing Lily's settings and partition layout.
A permitted operator can reset a paired Lily, then deploy firmware or erase and
replace it. Erasing registered firmware requires an unpaired inventory device,
the detected board identity and confirmation from the operator. **Flash another
board** keeps the chosen program for the next board. Verified flashes appear
under **Settings → Audit → USB flashes**, with board type, MAC, firmware program
and revision, actor and time.

If detection fails on a XIAO, enter its USB bootloader and select the serial
port again. On a board with BOOT and RESET buttons, hold **BOOT**, press and
release **RESET**, then release **BOOT**. If an unregistered board contains
demo or other firmware, select its Lily model, confirm the erase, and choose
**Erase and install Lily**. The portal prepares and verifies the factory
package before erasing the board. Known Lily boards use the existing update
or recovery flow. Updates require a matching partition layout.

If an ESP32-S3 was written with an earlier factory package and Lily could
not read its boot identity over native USB, reconnect through the board's
**UART** or **COM** USB-to-UART connector if available. Resume the factory
flash for the same board. When the installed image matches the staged
package, Lily can verify it without rewriting flash.

The **Flash log** at the bottom of the USB dialog shows board detection,
server build stages, and USB write and verification progress. If a step
fails, use **Copy log** before closing the dialog. Server build diagnostics
can include the failing stage, PlatformIO exit code, and source locations.

### Platform audit history

**Settings → Audit** shows recorded platform requests, sign-ins, sign-outs,
and verified USB flashes in one table. Apply filters for the affected object,
object type, action type, username, time range, recorded values, description,
or result. **Export CSV** downloads every matching record across all pages.
Use the **USB flashes** category to see firmware deployments.

Changes to tracked records show approved fields from before and after the
operation. Passwords, tokens, secret configuration, and raw request payloads
are excluded. Reads, rejected requests, and older events may have no recorded
values. Portal sign-out revokes the active server session.

### USB flashing on a LAN over HTTP

**Settings → General → USB flashing** allows HTTP by default. Turn it off
to require HTTPS for all USB flash requests. For HTTPS terminated by a reverse
proxy, configure the proxy as a trusted peer in the backend's
`TRUSTED_PROXY_IPS` setting and pass its HTTPS scheme in
`X-Forwarded-Proto`.

On each flashing PC, open
`chrome://flags/#unsafely-treat-insecure-origin-as-secure` in Chrome or
`edge://flags/#unsafely-treat-insecure-origin-as-secure` in Edge. Enter the exact
Lily origin, including the port, for example `http://192.168.1.100:6080`. Set the
flag to **Enabled**, relaunch the browser, and open Lily at that address.
Managed deployments can use the browser's
`OverrideSecurityRestrictionsOnInsecureOrigin` policy for the same exact origin.
Use this only on a trusted LAN since HTTP sends the session and firmware
package without transport encryption.

The `firmware.publish` permission allows trusted firmware developers to edit
programs and publish source that runs on devices with factory credentials. The
built-in Superuser role includes it. Changes to numeric variables such as GPIO
pins, LED count, and heartbeat interval take effect the next time a device is
flashed. Custom integer macros use the `LILY_USER_` prefix and must be referenced
by the firmware source.

To upload source, ZIP the contents of a Lily-compatible PlatformIO project.
Put `src/`, optional `include/`, and vendored C/C++ libraries under
`lib/<library>/src/` at the archive root. The portal stores the ZIP for download.
The builder uses those source trees with the selected Lily profile, its
PlatformIO configuration and its dependencies. It generates `device_config.h`
for each device. Keep generated credentials, local build output, and Git
metadata out of the archive. Local project configuration and scripts in the
ZIP are preserved for download. They are skipped by the portal's build.
