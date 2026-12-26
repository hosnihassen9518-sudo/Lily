import '../services/light_command_queue.dart';
import '../widgets/color_wheel.dart';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../models/device.dart';
import '../state/app_state.dart';
import '../widgets/device_picture.dart';
import '../widgets/playback_refresher.dart';

import 'schedules_screen.dart';
import 'device_configuration_screen.dart';
import 'music_screen.dart';

class DeviceScreen extends StatefulWidget {
  final int deviceId;
  const DeviceScreen({super.key, required this.deviceId});

  @override
  State<DeviceScreen> createState() => _DeviceScreenState();
}

class _DeviceScreenState extends State<DeviceScreen> {
  LightCommandQueue? _lightQueue;

  Map<String, Object?> lightValues() {
    final d = device!;
    return {
      'enabled': device!.lightEnabled,
      if (d.hasCapability('brightness')) 'brightness': brightness.round(),
      if (d.hasCapability('rgb')) ...{
        if (d.hasCapability('animation') && animation != null)
          'animation': animation,
        'r': (color.r * 255).round(),
        'g': (color.g * 255).round(),
        'b': (color.b * 255).round(),
      },
    };
  }

  void queueLight() {
    _lightQueue?.enqueue(lightValues());
  }

  Future<void> flushLight() async {
    await _lightQueue?.enqueue(lightValues(), immediate: true);
  }

  bool initialized = false;
  bool changingLightPower = false;
  String? animation;
  String? lastReported;
  double brightness = 100;
  double volume = 50;
  Color color = Colors.white;

  Device? get device {
    for (final d in context.read<AppState>().devices) {
      if (d.id == widget.deviceId) return d;
    }
    return null;
  }

  void initialize(Device d) {
    final reported = d.genericState['light'];
    if (reported is Map && const ['solid', 'breathe', 'rainbow'].contains(reported['animation'])) {
      final mode = reported['animation'] as String;
      if (mode != lastReported && _lightQueue?.latestIntent == null) {
        animation = mode;
        lastReported = mode;
      }
    }
    if (initialized) return;
    brightness = d.brightness.toDouble();
    volume = d.volume.toDouble();
    color = Color.fromARGB(255, d.r, d.g, d.b);
    final api = context.read<AppState>().api;
    _lightQueue = api.lightCommandsFor(
      d.id,
      onError: (error) {
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(
              content: Text(error.toString().replaceFirst('Exception: ', '')),
            ),
          );
        }
      },
    );
    _lightQueue?.reconcile();
    final pending = _lightQueue?.latestIntent;
    if (pending != null) {
      animation = pending['animation'] as String?;
      brightness = (pending['brightness'] as int? ?? d.brightness).toDouble();
      color = Color.fromARGB(
        255,
        pending['r'] as int? ?? d.r,
        pending['g'] as int? ?? d.g,
        pending['b'] as int? ?? d.b,
      );
    }
    initialized = true;
  }

  Future<void> _run(Future<void> Function() fn, {bool refresh = true}) async {
    try {
      await fn();
      if (mounted && refresh) await context.read<AppState>().refresh();
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(e.toString().replaceFirst('Exception: ', ''))),
      );
    }
  }

  Future<void> _setLightPower(int deviceId, bool enabled) async {
    setState(() => changingLightPower = true);
    await _run(() async {
      final values = _lightQueue?.latestIntent;
      if (values == null) {
        await context.read<AppState>().api.setLight(deviceId, enabled: enabled);
      } else {
        await _lightQueue!.enqueue({
          ...values,
          'enabled': enabled,
        }, immediate: true);
      }
    });
    if (mounted) setState(() => changingLightPower = false);
  }

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppState>();
    final matches = state.devices.where((e) => e.id == widget.deviceId);
    if (matches.isEmpty) {
      return const Scaffold(body: Center(child: Text('Device not found')));
    }
    final d = matches.first;
    initialize(d);
    final theme = Theme.of(context);

    return Theme(
      data: theme,
      child: Scaffold(
        backgroundColor: theme.scaffoldBackgroundColor,
        appBar: AppBar(
          title: Row(
            children: [
              Expanded(child: Text(d.displayName)),
              const SizedBox(width: 12),
              Semantics(
                label: d.online ? 'Device online' : 'Device offline',
                child: Container(
                  width: 12,
                  height: 12,
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    color: d.online ? Colors.green : Colors.orange,
                  ),
                ),
              ),
            ],
          ),
          actions: [
            IconButton(
              tooltip: 'Refresh playback status',
              onPressed: () => _run(() => state.refresh(), refresh: false),
              icon: const Icon(Icons.refresh),
            ),
          ],
        ),
        body: PlaybackRefresher(
          child: ListView(
            padding: const EdgeInsets.all(18),
            children: [
              Card(
                child: ListTile(
                  leading: SizedBox(
                    width: 56,
                    height: 48,
                    child: ClipRRect(
                      borderRadius: BorderRadius.circular(10),
                      child: DevicePicture(device: d),
                    ),
                  ),
                  title: Text(d.catalogName),
                ),
              ),
              if (d.supportsAudio) ...[
                const SizedBox(height: 12),
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(18),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const Text(
                          'Music',
                          style: TextStyle(
                            fontSize: 18,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                        const SizedBox(height: 8),
                        Text(
                          d.currentTrackTitle ??
                              (d.audioLoaded
                                  ? 'Installed audio'
                                  : 'Choose something to play'),
                        ),
                        const SizedBox(height: 4),
                        Text(
                          !d.online
                              ? 'Offline — reconnect Lily to play'
                              : d.audioDownloading
                              ? 'Downloading MP3...'
                              : d.audioPlaying
                              ? (d.audioSource == 'stream'
                                    ? 'Playing over Wi-Fi'
                                    : 'Playing from Lily storage')
                              : 'Stopped',
                          style: TextStyle(
                            color: d.audioPlaying
                                ? theme.colorScheme.primary
                                : theme.colorScheme.onSurfaceVariant,
                          ),
                        ),
                        if (d.audioDownloading)
                          const Padding(
                            padding: EdgeInsets.only(top: 10),
                            child: LinearProgressIndicator(),
                          ),
                        const SizedBox(height: 12),
                        Wrap(
                          spacing: 8,
                          runSpacing: 8,
                          children: [
                            FilledButton.tonalIcon(
                              onPressed: () => Navigator.push(
                                context,
                                MaterialPageRoute(
                                  builder: (_) => MusicScreen(deviceId: d.id),
                                ),
                              ),
                              icon: const Icon(Icons.library_music),
                              label: const Text('Choose music'),
                            ),
                            FilledButton.icon(
                              onPressed:
                                  d.online &&
                                      (d.audioLoaded || d.streamAvailable) &&
                                      !d.audioDownloading
                                  ? () => _run(() => state.api.playAudio(d.id))
                                  : null,
                              icon: const Icon(Icons.play_arrow),
                              label: const Text('Play'),
                            ),
                            OutlinedButton.icon(
                              onPressed:
                                  d.online &&
                                      (d.audioPlaying || d.audioDownloading)
                                  ? () => _run(() => state.api.stopAudio(d.id))
                                  : null,
                              icon: const Icon(Icons.stop),
                              label: const Text('Stop'),
                            ),
                          ],
                        ),
                        if (d.audioError?.isNotEmpty == true)
                          Text(
                            d.audioError!,
                            style: TextStyle(color: theme.colorScheme.error),
                          ),
                        if (d.hasCapability('volume')) ...[
                          const SizedBox(height: 14),
                          Text('Volume: ${volume.round()}%'),
                          Slider(
                            value: volume,
                            min: 0,
                            max: 100,
                            divisions: 20,
                            onChanged: d.online
                                ? (v) => setState(() => volume = v)
                                : null,
                            onChangeEnd: d.online
                                ? (v) => _run(
                                    () => state.api.setVolume(d.id, v.round()),
                                  )
                                : null,
                          ),
                        ],
                        if (!kIsWeb)
                          Padding(
                            padding: const EdgeInsets.only(top: 10),
                            child: Text(
                              'Choose music to browse server tracks or upload an MP3 from your phone.',
                              style: TextStyle(
                                color: theme.colorScheme.onSurfaceVariant,
                              ),
                            ),
                          ),
                      ],
                    ),
                  ),
                ),
              ],
              if (d.hasCapability('power') && !d.supportsLight)
                Card(
                  child: SwitchListTile(
                    title: const Text('Power'),
                    value: d.genericState['enabled'] == true,
                    onChanged: d.online
                        ? (v) => _run(
                            () => state.api.genericCommand(d.id, 'power', {
                              'enabled': v,
                            }),
                          )
                        : null,
                  ),
                ),
              if (d.supportsLight)
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(18),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            const Expanded(
                              child: Text(
                                'Light',
                                style: TextStyle(
                                  fontSize: 18,
                                  fontWeight: FontWeight.w800,
                                ),
                              ),
                            ),
                            Switch(
                              value: d.lightEnabled,
                              onChanged: d.online && !changingLightPower
                                  ? (enabled) => _setLightPower(d.id, enabled)
                                  : null,
                            ),
                          ],
                        ),
                        if (d.hasCapability('brightness')) ...[
                          const SizedBox(height: 12),
                          Text('Brightness: ${brightness.round()}%'),
                          Slider(
                            value: brightness,
                            min: 0,
                            max: 100,
                            onChanged: d.online
                                ? (v) {
                                    setState(() => brightness = v);
                                    queueLight();
                                  }
                                : null,
                            onChangeEnd: d.online ? (_) => flushLight() : null,
                          ),
                        ],
                        if (d.hasCapability('rgb')) ...[
                          const SizedBox(height: 12),
                          if (d.hasCapability('animation'))
                            DropdownButton<String>(
                              hint: const Text('Choose animation'),
                              value: animation,
                              items: const [
                                DropdownMenuItem(value: 'solid', child: Text('Solid')),
                                DropdownMenuItem(value: 'breathe', child: Text('Breathe')),
                                DropdownMenuItem(value: 'rainbow', child: Text('Rainbow')),
                              ],
                              onChanged: d.online ? (v) {
                                setState(() => animation = v);
                                flushLight();
                              } : null,
                            ),
                          const Text('Color'),
                          const SizedBox(height: 10),
                          ColorWheel(
                            color: color,
                            onChanged: d.online
                                ? (value) {
                                    setState(() {
                                      color = value;
                                      if (d.hasCapability('animation') && animation != 'breathe') animation = 'solid';
                                    });
                                    queueLight();
                                  }
                                : null,
                            onChangeEnd: d.online ? flushLight : null,
                          ),
                          Center(
                            child: TextButton(
                              onPressed: d.online
                                  ? () {
                                      setState(() {
                                      color = Colors.white;
                                      if (d.hasCapability('animation') && animation != 'breathe') animation = 'solid';
                                    });
                                      flushLight();
                                    }
                                  : null,
                              child: const Text('White'),
                            ),
                          ),
                        ],
                      ],
                    ),
                  ),
                ),
              const SizedBox(height: 12),
              if (d.supportsLight || d.supportsAudio)
                FilledButton.tonalIcon(
                  onPressed: () => Navigator.push(
                    context,
                    MaterialPageRoute(
                      builder: (_) => SchedulesScreen(device: d),
                    ),
                  ),
                  icon: const Icon(Icons.schedule),
                  label: const Text('Schedules'),
                ),
              const SizedBox(height: 24),
              OutlinedButton.icon(
                onPressed: () => Navigator.push(
                  context,
                  MaterialPageRoute(
                    builder: (_) => DeviceConfigurationScreen(deviceId: d.id),
                  ),
                ),
                icon: const Icon(Icons.settings),
                label: const Text('Configuration'),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
