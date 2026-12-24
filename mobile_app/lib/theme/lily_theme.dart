import 'package:flutter/material.dart';

import '../models/device.dart';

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
    Color(0xffeaf8f6),
    Color(0xff102f39),
    Color(0xff116357),
    Color(0xff116357),
    Color(0xffccece1),
    Color(0xffc3e4f0),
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
    Color(0xfffff5f0),
    Color(0xff442742),
    Color(0xff913c65),
    Color(0xff913c65),
    Color(0xfff3dbe9),
    Color(0xffe6dcfc),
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
  String get image => 'assets/storefront/themes/$art.webp';

  static LilyTheme? fromPreference(String? name) =>
      values.where((theme) => theme.name == name).firstOrNull;

  static LilyTheme forDevice(Device? device) {
    if (device == null) return kids;

    // Factory identity stays stable when the owner renames the device.
    for (final identity in [
      device.themeKey,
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
      if (key.contains('home-design') ||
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
      this == home || this == gaming ? const Color(0xfff9f4e9) : primary;

  ThemeData get data {
    final scheme = ColorScheme.fromSeed(seedColor: primary).copyWith(
      primary: primary,
      onPrimary: Colors.white,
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
      fontFamily: 'Liberation Sans',
      scaffoldBackgroundColor: surface,
      appBarTheme: AppBarTheme(
        backgroundColor: headerBackground,
        centerTitle: false,
        foregroundColor: headerText,
        elevation: 0,
      ),
      cardTheme: CardThemeData(
        color: Colors.white,
        elevation: 0,
        margin: EdgeInsets.zero,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(24),
          side: BorderSide(color: soft),
        ),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: Colors.white,
        border: OutlineInputBorder(borderRadius: BorderRadius.circular(16)),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(16),
          borderSide: BorderSide(color: soft),
        ),
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: ButtonStyle(
          minimumSize: const WidgetStatePropertyAll(Size(44, 44)),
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
        style: OutlinedButton.styleFrom(minimumSize: const Size(44, 44)),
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
