import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:lily_mobile/main.dart';
import 'package:lily_mobile/screens/discover_screen.dart';
import 'package:lily_mobile/screens/storefront_view.dart';
import 'package:lily_mobile/models/device.dart';
import 'package:lily_mobile/models/home.dart';
import 'package:lily_mobile/state/app_state.dart';
import 'package:lily_mobile/widgets/device_card.dart';
import 'package:lily_mobile/widgets/lily_logo.dart';
import 'package:lily_mobile/theme/lily_theme.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  for (final width in [320.0, 390.0]) {
    testWidgets('Storefront artwork and uniform cards fit at $width', (
      tester,
    ) async {
      tester.view.physicalSize = Size(width, 1000);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final state = AppState();
      state.api.token = 'theme-verification-only';
      state.homes = [
        const LilyHome(id: 1, name: 'My Home', timezone: 'Europe/Paris'),
      ];
      state.rooms = [
        const LilyRoom(id: 1, homeId: 1, name: 'testing', icon: null),
      ];
      state.devices = [
        Device.fromJson({
          'id': 1,
          'serial_number': 'THEME-TEST',
          'name': 'Lily Audio Light',
          'online': true,
          'status': 'ONLINE',
          'smart_home': {
            'home_id': 1,
            'room_id': 1,
            'capabilities': ['power', 'light', 'audio'],
          },
        }),
        Device.fromJson({
          'id': 2,
          'serial_number': 'GAMING-TEST',
          'name': 'A long name for the gaming light beside the desk',
          'model': 'Prism RGB Tower',
          'smart_home': {
            'model_key': 'prism_tower',
            'home_id': 1,
            'room_id': 1,
            'capabilities': ['power', 'light', 'brightness', 'rgb'],
          },
        }),
      ];
      await tester.pumpWidget(
        ChangeNotifierProvider.value(value: state, child: const LilyApp()),
      );
      await tester.pumpAndSettle();
      expect(
          find.descendant(
              of: find.byType(AppBar), matching: find.byType(LilyLogo)),
          findsOneWidget);
      expect(find.text('Kid Friendly'), findsOneWidget);
      expect(find.text('My devices'), findsOneWidget);
      final navigation = find.byType(NavigationBar);
      for (final (label, icon) in [
        ('Devices', Icons.devices),
        ('Home', Icons.home_work_outlined),
        ('Music', Icons.library_music_outlined),
        ('Discover', Icons.storefront_outlined),
        ('Profile', Icons.person_outline),
      ]) {
        final labelFinder =
            find.descendant(of: navigation, matching: find.text(label));
        final iconFinder =
            find.descendant(of: navigation, matching: find.byIcon(icon));
        expect(tester.renderObject<RenderParagraph>(labelFinder).textAlign,
            TextAlign.center);
        final labelCenter = tester.getCenter(labelFinder);
        final iconCenter = tester.getCenter(iconFinder);
        expect(labelCenter.dx, closeTo(iconCenter.dx, 0.1));
        expect(labelCenter.dy, greaterThan(iconCenter.dy));
      }
      expect(find.byTooltip('Home configuration'), findsOneWidget);
      expect(find.byTooltip('Connected'), findsOneWidget);
      expect(find.byTooltip('Disconnected'), findsOneWidget);
      expect(find.byTooltip('No music loaded'), findsOneWidget);
      final cards = find.byType(DeviceCard);
      expect(cards, findsNWidgets(2));
      final towerImage = find.descendant(
        of: cards.last,
        matching: find.byWidgetPredicate((widget) =>
            widget is Image &&
            widget.image is AssetImage &&
            (widget.image as AssetImage)
                .assetName
                .endsWith('/prism-tower-photo.webp')),
      );
      expect(towerImage, findsOneWidget);
      expect(tester.getSize(cards.first), tester.getSize(cards.last));
      final towerTitle =
          find.text('A long name for the gaming light beside the desk');
      await tester.ensureVisible(towerTitle);
      await tester.pumpAndSettle();
      await tester.tap(towerTitle);
      await tester.pumpAndSettle();
      expect(state.theme, LilyTheme.gaming);
      await tester.pageBack();
      await tester.pumpAndSettle();
      expect(find.text('Gaming'), findsOneWidget);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox());
      state.dispose();
    });
  }

  testWidgets('Discover precedes Profile and hides the app header',
      (tester) async {
    tester.view.physicalSize = const Size(390, 750);
    tester.view.devicePixelRatio = 1;
    tester.view.padding = const FakeViewPadding(top: 24);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPadding);
    final state = AppState();
    state.api.token = 'test-session';
    await tester.pumpWidget(
        ChangeNotifierProvider.value(value: state, child: const LilyApp()));
    final discover = find.descendant(
        of: find.byType(NavigationBar), matching: find.text('Discover'));
    final profile = find.descendant(
        of: find.byType(NavigationBar), matching: find.text('Profile'));
    final navigation = find.byType(NavigationBar);
    expect(
        tester.getCenter(discover).dx, lessThan(tester.getCenter(profile).dx));
    expect(find.byType(AppBar), findsOneWidget);
    await tester.tap(discover);
    await tester.pumpAndSettle();
    expect(find.byType(DiscoverScreen), findsOneWidget);
    expect(find.byType(AppBar), findsNothing);
    expect(find.text('My devices'), findsNothing);
    expect(tester.getTopLeft(find.byType(StorefrontView)).dy, 24);
    expect(tester.widget<NavigationBar>(navigation).selectedIndex, 3);
    final selectedIcon = find.descendant(
        of: navigation, matching: find.byIcon(Icons.storefront));
    expect(tester.getCenter(discover).dx,
        closeTo(tester.getCenter(selectedIcon).dx, 0.1));
    await tester.tap(profile);
    await tester.pumpAndSettle();
    expect(find.byType(AppBar), findsOneWidget);
    expect(find.byType(DiscoverScreen), findsNothing);
    expect(tester.widget<NavigationBar>(navigation).selectedIndex, 4);
    await tester.pumpWidget(const SizedBox());
    state.dispose();
  });

  testWidgets('Devices footer opens the entire LAN storefront', (tester) async {
    tester.view.physicalSize = const Size(390, 580);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final state = AppState();
    state.api.token = 'test-session';
    state.devices = [
      Device.fromJson(
          {'id': 1, 'serial_number': 'PIP', 'name': 'Pip Bunny Lamp'}),
      Device.fromJson({'id': 2, 'serial_number': 'DOZY', 'name': 'Dozy Bear'}),
    ];
    await tester.pumpWidget(
        ChangeNotifierProvider.value(value: state, child: const LilyApp()));
    await tester.pumpAndSettle();
    for (final (index, photo) in [(0, 'pip-bunny'), (1, 'dozy-bear')]) {
      final card = find.byType(DeviceCard).at(index);
      expect(
          find.descendant(
              of: card,
              matching: find.byWidgetPredicate(
                (widget) =>
                    widget is Image &&
                    widget.image is AssetImage &&
                    (widget.image as AssetImage)
                        .assetName
                        .endsWith('/$photo-photo.webp'),
              )),
          findsOneWidget);
    }
    final footer = find.byKey(const ValueKey('discover-footer'));
    await tester.scrollUntilVisible(footer, 100);
    await tester.pumpAndSettle();
    final logo = find.descendant(of: footer, matching: find.byType(LilyLogo));
    final label = find.descendant(of: footer, matching: find.text('Discover'));
    expect(tester.getCenter(label).dx, closeTo(tester.getCenter(logo).dx, 0.1));
    expect(tester.getCenter(label).dy, greaterThan(tester.getCenter(logo).dy));
    await tester.tap(footer);
    await tester.pumpAndSettle();
    expect(find.byType(DiscoverScreen), findsOneWidget);
    final view = tester.widget<StorefrontView>(find.byType(StorefrontView));
    expect(view.uri.origin, 'http://192.168.1.28:8080');
    expect(view.uri.path, '/');
    await tester.pumpWidget(const SizedBox());
    state.dispose();
  });

  test(
    'automatic selection uses factory model and manual choice persists',
    () async {
      SharedPreferences.setMockInitialValues({});
      final state = AppState();
      final device = Device.fromJson({
        'id': 3,
        'serial_number': 'BIRTHDAY',
        'name': 'Gaming room light',
        'smart_home': {'model_key': 'custom_plaque'},
      });
      state.devices = [Device.fromJson(device.toJson())];
      state.selectDevice(device.id);
      expect(state.theme, LilyTheme.birthday);

      await state.setThemePreference(LilyTheme.home);
      expect(state.theme, LilyTheme.home);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString('storefront_theme'), 'home');
      await state.setThemePreference(null);
      expect(state.theme, LilyTheme.birthday);
      expect(prefs.getString('storefront_theme'), 'automatic');
      state.dispose();
    },
  );
}
