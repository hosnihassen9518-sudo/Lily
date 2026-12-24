# Lily Flutter App

One Flutter codebase for Android, iOS, and Web.

## Device controls and Configuration

Version 0.10.0 keeps everyday controls on the device page and moves rename,
Information, Location, Wi-Fi and removal into the bottom Configuration entry.
Color, brightness, music and volume appear only for models supporting them.
Admin-managed model features and backend deployment requirements are documented
in [Model features and Configuration](../docs/model-features-and-configuration.md).

## Implemented

- User registration
- Login/logout and saved JWT
- Device list
- Online/offline status, auto refresh every 15 seconds
- Secure Wi-Fi provisioning flow
- Short-lived account/device pairing token
- RGB light control
- Brightness
- Color presets
- Audio play/stop/volume
- Music catalog
- Server MP3 download
- Direct local MP3 upload to ESP32
- Schedule list/create/delete

## Generate native Flutter folders

Flutter itself is not installed in the build environment used to prepare this project, so the source application is complete but the generated Android/iOS/Web runner folders are intentionally not checked in.

On your development PC:

```powershell
cd mobile_app
flutter create . --platforms=android,ios,web
flutter pub get
```

The existing `lib/` and `pubspec.yaml` are kept.

## Backend address

Tap the gear icon at the top right of the login screen or main screen to set
the server IP address/hostname, port (default 6100), and HTTP/HTTPS protocol.
The app adds `/api/v1` automatically and saves settings on this device across
restarts. A saved address overrides the build-time `BACKEND_URL` default.
Changing servers clears the current login and loaded devices; sign in again
on the selected server. Saving the same address keeps your session.

Use the Ubuntu server's LAN IP, not the container name `backend`. Backend
settings do not change the ESP32's own server configuration.

For a physical phone, the backend must be reachable on your LAN.

Example:

```powershell
flutter run --dart-define=BACKEND_URL=http://192.168.1.50:6100/api/v1
```

For Android emulator:

```powershell
flutter run --dart-define=BACKEND_URL=http://10.0.2.2:6100/api/v1
```

For Flutter Web on the same PC:

```powershell
flutter run -d chrome --dart-define=BACKEND_URL=http://127.0.0.1:6100/api/v1
```

## Android Wi-Fi permissions

After `flutter create .`, make sure AndroidManifest.xml contains the permissions required by the `wifi_iot` package, including nearby Wi-Fi/location permissions appropriate for your Android SDK level.

## iOS Wi-Fi

iOS requires the Hotspot Configuration capability for programmatic Wi-Fi joining. Add it in Xcode for the Runner target.

## Important web limitation

Browsers generally cannot programmatically join an ESP32 Wi-Fi network. The same Flutter app can run on Web for account/device control, but initial Wi-Fi provisioning is intended for Android/iOS.

## Device lifecycle and session policy

See [0.8.0 provisioning, login duration, Wi-Fi changes, and account reset](../docs/device-lifecycle-and-session-policy.md).

## Phone name and launcher icon

Android and iOS display the application as **Lily** and use the existing smiling-cloud artwork for the launcher icon. The artwork is stored at `assets/branding/lily_cloud.png`; the Android density resources and iOS AppIcon catalog are generated and committed. Regenerate them from `mobile_app` using:

```sh
flutter pub get
dart run tool/generate_launcher_icons.dart
```

The generation wrapper preserves the existing Xcode configuration because the icon generator also rewrites unrelated asset-symbol settings.

The branding update is version 0.8.1 (build 6). Package/bundle identifiers remain the existing values so the display-name change can be installed as an update with the same signing key.

## Discover more and the storefront catalog

Discover more opens the configured storefront inside the Android and iOS app.
The default is `http://192.168.1.104:8080`. Use the same Wi-Fi or LAN as the
storefront server. Builds can use a different address with
`--dart-define=STOREFRONT_URL=https://store.example.com`.

For the portal and device photos, deploy the Lily backend with
`STOREFRONT_BASE_URL` set to the same storefront. **Models & features →
Storefront catalog** reads the live products. Link a product in a hardware
model's **Device picture** setting or use **Create linked model** and fill in
the product's actual firmware target and capabilities. The SKU keeps photos
linked as the storefront changes.

The Lily Test APK installs as a separate Android app. The normal release APK
uses the existing signing identity.
