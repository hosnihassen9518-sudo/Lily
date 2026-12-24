import 'package:flutter/material.dart';

import '../models/device.dart';
import 'theme_motion.dart';

// Colors, wordmark gradients, and imagery from Lily-Storefront.
enum LilyTheme {
  kids(
    'Kid Friendly',
    'kids',
    Color(0xfffffdfb),
    Color(0xff171718),
    Color(0xff60469e),
    Color(0xffffe169),
    Color(0xffeee6fa),
    Color(0xffdceffc),
    Color(0xffcbe9f5),
    [Color(0xff8238a0), Color(0xff2375a3), Color(0xff9b4b1f)],
  ),
  gaming(
    'Gaming',
    'gaming',
    Color(0xff0c1226),
    Color(0xffeafaff),
    Color(0xff64ffda),
    Color(0xff1a3157),
    Color(0xff203552),
    Color(0xff2e2251),
    Color(0xff071c2a),
    [Color(0xff52b8ff), Color(0xff7bffb4)],
  ),
  home(
    'Home Design',
    'home',
    Color(0xfffaf4e9),
    Color(0xff182738),
    Color(0xff26466b),
    Color(0xff213b59),
    Color(0xffe6d9c2),
    Color(0xffd9e3ea),
    Color(0xffede1ce),
    [Color(0xffcab078), Color(0xffffead2)],
  ),
  birthday(
    'Birthday',
    'birthday',
    Color(0xfffff7fa),
    Color(0xff472547),
    Color(0xff94216d),
    Color(0xffa31b73),
    Color(0xffffcfeb),
    Color(0xffc9efff),
    Color(0xffffe4de),
    [Color(0xff723ca8), Color(0xffce5377)],
  );

  const LilyTheme(
    this.label,
    this.art,
    this.surface,
    this.ink,
    this.primary,
    this.cta,
    this.soft,
    this.tileAlt,
    this.hero,
    this.markColors,
  );

  final String label, art;
  final Color surface, ink, primary, cta, soft, tileAlt, hero;
  final List<Color> markColors;
  String get storeId => switch (this) {
        kids => 'kid-friendly',
        home => 'home-design',
        gaming => 'gaming',
        birthday => 'birthday',
      };

  static LilyTheme? fromStoreId(String? id) =>
      values.where((theme) => theme.storeId == id).firstOrNull;

  String get headline => switch (this) {
        kids => 'Little lights.\nBig adventures.',
        home => 'A softer\nkind of light.',
        gaming => 'Light up\nyour game.',
        birthday => 'Make a birthday\nglow.',
      };

  LinearGradient get header => LinearGradient(
          colors: switch (this) {
        kids => const [
            Color(0xffffb6bf),
            Color(0xffffeb98),
            Color(0xffb5eac5),
            Color(0xffadddfc),
            Color(0xffd5c2ff)
          ],
        home => const [Color(0xff182b48), Color(0xff293a53), Color(0xff434753)],
        gaming => const [
            Color(0xff101530),
            Color(0xff13444b),
            Color(0xff301952)
          ],
        birthday => const [
            Color(0xffffb7da),
            Color(0xffffdd9a),
            Color(0xffc6efff),
            Color(0xffe4c9ff)
          ],
      });

  String get image => 'assets/storefront/themes/$art.webp';

  static LilyTheme? fromPreference(String? name) =>
      values.where((theme) => theme.name == name).firstOrNull;

  static LilyTheme forDevice(Device? device) {
    if (device == null) return kids;

    // Factory identity stays stable when the owner renames the device.
    for (final identity in [
      device.themeKey,
      device.imageKey,
      device.modelKey,
      device.modelName,
      device.model,
      device.deviceTypeKey,
      device.deviceTypeName,
    ]) {
      final key = identity?.toLowerCase().replaceAll(
            RegExp(r'[^a-z0-9]+'),
            '-',
          );
      if (key == null) continue;
      if (key.contains('birthday') || key.contains('custom-plaque')) {
        return birthday;
      }
      if (key.contains('gaming') ||
          key.contains('gamer') ||
          key.contains('prism') ||
          key.contains('pulse-bar')) {
        return gaming;
      }
      if (key == 'home' ||
          key.contains('home-design') ||
          key.contains('blossom') ||
          key.contains('fold-vase')) {
        return home;
      }
      if (key == 'kids' ||
          key.contains('kid-friendly') ||
          key.contains('pip-bunny') ||
          key.contains('dozy-bear')) {
        return kids;
      }
    }
    if (device.appearanceKey == 'gaming') return gaming;
    if (device.appearanceKey == 'kids') return kids;
    if (device.hasCapability('rgb') && !device.supportsAudio) return gaming;
    if (device.supportsLight && !device.supportsAudio) return home;
    return kids;
  }

  Color get headerBackground => switch (this) {
        home => const Color(0xff182b48),
        gaming => const Color(0xff13333c),
        _ => surface,
      };

  Color get headerText =>
      this == home || this == gaming ? const Color(0xfff9f4e9) : ink;

  ThemeData get data {
    final dark = this == gaming;
    final scheme = ColorScheme.fromSeed(
      seedColor: primary,
      brightness: dark ? Brightness.dark : Brightness.light,
    ).copyWith(
      primary: primary,
      onPrimary: dark ? const Color(0xff082e29) : Colors.white,
      primaryContainer: soft,
      onPrimaryContainer: ink,
      secondaryContainer: tileAlt,
      onSecondaryContainer: ink,
      tertiaryContainer: const Color(0xffffd9c6),
      surface: surface,
      onSurface: ink,
    );
    return ThemeData(
      colorScheme: scheme,
      brightness: scheme.brightness,
      fontFamily: 'Liberation Sans',
      scaffoldBackgroundColor: surface,
      appBarTheme: AppBarTheme(
        backgroundColor: headerBackground,
        centerTitle: false,
        foregroundColor: headerText,
        elevation: 0,
      ),
      cardTheme: CardThemeData(
        color: dark ? const Color(0xff171f3b) : Colors.white,
        elevation: 0,
        margin: EdgeInsets.zero,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(24),
          side: BorderSide(color: soft),
        ),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: dark ? const Color(0xff171f3b) : Colors.white,
        border: OutlineInputBorder(borderRadius: BorderRadius.circular(16)),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(16),
          borderSide: BorderSide(color: soft),
        ),
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: ButtonStyle(
          minimumSize: const WidgetStatePropertyAll(Size(44, 44)),
          backgroundBuilder: dark ? RgbOutline.button : null,
          backgroundColor: WidgetStateProperty.resolveWith(
            (states) => states.contains(WidgetState.disabled) ? null : cta,
          ),
          foregroundColor: WidgetStateProperty.resolveWith(
            (states) => states.contains(WidgetState.disabled)
                ? null
                : this == kids
                    ? ink
                    : Colors.white,
          ),
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: ButtonStyle(
          minimumSize: const WidgetStatePropertyAll(Size(44, 44)),
          backgroundBuilder: dark ? RgbOutline.button : null,
        ),
      ),
      navigationBarTheme: NavigationBarThemeData(
        backgroundColor: surface,
        indicatorColor: soft,
      ),
      snackBarTheme: const SnackBarThemeData(
        behavior: SnackBarBehavior.floating,
      ),
    );
  }
}
