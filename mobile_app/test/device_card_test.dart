import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';
import 'package:lily_mobile/models/device.dart';
import 'package:lily_mobile/services/api_service.dart';
import 'package:lily_mobile/state/app_state.dart';
import 'package:lily_mobile/widgets/device_card.dart';

void main() {
  testWidgets('Home light control sends on then off without opening device',
      (tester) async {
    var enabled = false;
    final commands = <bool>[];
    Map<String, dynamic> device() => {
          'id': 1,
          'serial_number': 'test',
          'online': true,
          'light': {'enabled': enabled},
          'smart_home': {
            'capabilities': ['power', 'light']
          },
        };
    final api = ApiService(client: MockClient((request) async {
      if (request.method == 'PUT') {
        expect(request.url.path, endsWith('/devices/1/light'));
        final body = jsonDecode(request.body) as Map;
        expect(body.keys, ['enabled']);
        enabled = body['enabled'] as bool;
        commands.add(enabled);
        return http.Response('{"mqtt_published":true}', 200);
      }
      return http.Response(
          request.url.path.endsWith('/devices') ? jsonEncode([device()]) : '[]',
          200);
    }));
    api.token = 'login-token';
    final state = AppState(api: api)..devices = [Device.fromJson(device())];
    await tester.pumpWidget(ChangeNotifierProvider.value(
        value: state,
        child: MaterialApp(
            home: Scaffold(
                body: Builder(
                    builder: (context) => DeviceCard(
                        device: context.watch<AppState>().devices.first))))));
    await tester.tap(find.byTooltip('Turn on'));
    await tester.pumpAndSettle();
    expect(commands, [true]);
    await tester.tap(find.byTooltip('Turn off'));
    await tester.pumpAndSettle();
    expect(commands, [true, false]);
    expect(find.byTooltip('Turn on'), findsOneWidget);
  });

  testWidgets('Music control plays and stops the loaded track', (tester) async {
    var playing = false;
    final commands = <String>[];
    Map<String, dynamic> device() => {
          'id': 8,
          'serial_number': 'music-test',
          'online': true,
          'audio': {'loaded': true, 'playing': playing},
          'smart_home': {
            'capabilities': ['audio']
          },
        };
    final api = ApiService(client: MockClient((request) async {
      if (request.method == 'POST') {
        commands.add(request.url.path);
        playing = request.url.path.endsWith('/play');
        return http.Response('{}', 200);
      }
      return http.Response(
          request.url.path.endsWith('/devices') ? jsonEncode([device()]) : '[]',
          200);
    }));
    api.token = 'login-token';
    final state = AppState(api: api)..devices = [Device.fromJson(device())];
    await tester.pumpWidget(ChangeNotifierProvider.value(
        value: state,
        child: MaterialApp(
            home: Scaffold(
                body: Builder(
                    builder: (context) => DeviceCard(
                        device: context.watch<AppState>().devices.first))))));
    await tester.tap(find.byTooltip('Play music'));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Stop music'));
    await tester.pumpAndSettle();
    expect(commands.map((path) => path.split('/').last), ['play', 'stop']);
    expect(find.byTooltip('Play music'), findsOneWidget);
    expect(find.byTooltip('Turn on'), findsNothing);
  });

  test('Light and power commands report failed MQTT publishing', () async {
    final api = ApiService(
        client: MockClient(
            (_) async => http.Response('{"mqtt_published":false}', 200)));
    await expectLater(
        api.setLight(1,
            enabled: false, brightness: 100, r: 255, g: 255, b: 255),
        throwsA(isA<Exception>()));
    await expectLater(api.genericCommand(1, 'power', {'enabled': false}),
        throwsA(isA<Exception>()));
  });
}
