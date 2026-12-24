import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../models/device.dart';
import '../screens/device_screen.dart';
import '../state/app_state.dart';
import '../theme/lily_theme.dart';
import 'rename_device.dart';

class DeviceCard extends StatefulWidget {
  final Device device;
  const DeviceCard({super.key, required this.device});

  @override
  State<DeviceCard> createState() => _DeviceCardState();
}

class _DeviceCardState extends State<DeviceCard> {
  Device get device => widget.device;
  bool _sendingPower = false;
  bool _sendingAudio = false;
  bool get _hasAudio => device.audioLoaded || device.streamAvailable;
  bool get _canStopAudio => device.audioPlaying || device.audioDownloading;

  Future<void> _run(Future<void> Function(AppState) command) async {
    final state = context.read<AppState>();
    state.selectDevice(device.id);
    try {
      await command(state);
      await state.refresh();
    } catch (error) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(error.toString().replaceFirst('Exception: ', '')),
        ),
      );
    }
  }

  Future<void> _switchPower() async {
    if (!device.online || _sendingPower) return;
    final target = device;
    setState(() => _sendingPower = true);
    try {
      await _run(
        (state) => target.supportsLight
            ? state.api.setLight(target.id, enabled: !target.lightEnabled)
            : state.api.genericCommand(target.id, 'power', {
                'enabled': target.genericState['enabled'] != true,
              }),
      );
    } finally {
      if (mounted) setState(() => _sendingPower = false);
    }
  }

  Future<void> _switchAudio() async {
    if (!device.online || (!_hasAudio && !_canStopAudio) || _sendingAudio) {
      return;
    }
    final target = device;
    setState(() => _sendingAudio = true);
    try {
      await _run(
        (state) => (target.audioPlaying || target.audioDownloading)
            ? state.api.stopAudio(target.id)
            : state.api.playAudio(target.id),
      );
    } finally {
      if (mounted) setState(() => _sendingAudio = false);
    }
  }

  void _open() {
    context.read<AppState>().selectDevice(device.id);
    Navigator.of(context).push(
      MaterialPageRoute(builder: (_) => DeviceScreen(deviceId: device.id)),
    );
  }

  String get _image {
    if (device.hasCapability('brightness')) {
      return 'assets/storefront/features/feature-dimming.webp';
    }
    if (device.supportsAudio) {
      return 'assets/storefront/features/feature-music.webp';
    }
    if (device.supportsLight || device.hasCapability('power')) {
      return 'assets/storefront/features/feature-smart.webp';
    }
    return LilyTheme.forDevice(device).image;
  }

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final powerOn = device.supportsLight
        ? device.lightEnabled
        : device.genericState['enabled'] == true;
    final status = device.online
        ? 'Connected'
        : device.status == 'RESET_PENDING'
        ? 'Reset pending'
        : 'Disconnected';
    final nameStyle = Theme.of(context).textTheme.titleSmall!
        .copyWith(fontSize: 16, height: 1.15, fontWeight: FontWeight.w800);
    final nameHeight = math.max(
      48.0,
      MediaQuery.textScalerOf(context).scale(16) * 2.3,
    );

    return Card(
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: _open,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Stack(
              children: [
                Image.asset(
                  _image,
                  width: double.infinity,
                  height: 118,
                  fit: BoxFit.cover,
                  excludeFromSemantics: true,
                ),
                Positioned(
                  top: 10,
                  right: 10,
                  child: Tooltip(
                    message: status,
                    child: Container(
                      width: 14,
                      height: 14,
                      decoration: BoxDecoration(
                        color: device.online
                            ? const Color(0xff24834e)
                            : const Color(0xffed831b),
                        shape: BoxShape.circle,
                        border: Border.all(color: Colors.white, width: 2),
                      ),
                    ),
                  ),
                ),
              ],
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(10, 4, 8, 8),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  SizedBox(
                    height: nameHeight,
                    child: Row(
                      children: [
                        Expanded(
                          child: Text(
                            device.displayName,
                            style: nameStyle,
                            maxLines: 2,
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                        IconButton(
                          tooltip: 'Rename device',
                          icon: const Icon(Icons.edit_outlined, size: 17),
                          onPressed: () => renameDevice(context, device),
                        ),
                      ],
                    ),
                  ),
                  SizedBox(
                    height: 28,
                    child: Row(
                      children: [
                        if (device.supportsLight ||
                            device.hasCapability('power'))
                          const _FeatureIcon(
                            'Smart control',
                            Icons.phonelink_ring_outlined,
                          ),
                        if (device.hasCapability('brightness'))
                          const _FeatureIcon(
                            'Light intensity control',
                            Icons.brightness_medium_outlined,
                          ),
                        if (device.hasCapability('rgb'))
                          const _FeatureIcon(
                            'Light color',
                            Icons.palette_outlined,
                            asset: 'palette',
                          ),
                        if (device.supportsLight || device.supportsAudio)
                          const _FeatureIcon(
                            'Scheduled control',
                            Icons.schedule_outlined,
                          ),
                        if (device.supportsAudio)
                          const _FeatureIcon(
                            'Soft music player',
                            Icons.music_note_outlined,
                          ),
                      ],
                    ),
                  ),
                  const SizedBox(height: 4),
                  SizedBox(
                    height: 48,
                    child: Row(
                      children: [
                        if (device.supportsLight ||
                            device.hasCapability('power'))
                          IconButton(
                            style: IconButton.styleFrom(
                              backgroundColor: powerOn
                                  ? colors.primaryContainer
                                  : colors.secondaryContainer,
                              foregroundColor: colors.primary,
                            ),
                            isSelected: powerOn,
                            tooltip: powerOn ? 'Turn off' : 'Turn on',
                            onPressed: device.online && !_sendingPower
                                ? _switchPower
                                : null,
                            icon: _StoreIcon(
                              device.supportsLight ? 'lightbulb-off' : 'power',
                            ),
                            selectedIcon: _StoreIcon(
                              device.supportsLight ? 'lightbulb' : 'power',
                            ),
                          ),
                        if (device.supportsAudio)
                          IconButton(
                            style: IconButton.styleFrom(
                              backgroundColor: _canStopAudio
                                  ? colors.primaryContainer
                                  : colors.secondaryContainer,
                              foregroundColor: colors.primary,
                            ),
                            tooltip: _canStopAudio
                                ? 'Stop music'
                                : _hasAudio
                                ? 'Play music'
                                : 'No music loaded',
                            isSelected: _canStopAudio,
                            onPressed:
                                device.online &&
                                    !_sendingAudio &&
                                    (_hasAudio || _canStopAudio)
                                ? _switchAudio
                                : null,
                            icon: const Icon(
                              Icons.play_arrow_rounded,
                              size: 22,
                            ),
                            selectedIcon: const Icon(
                              Icons.stop_rounded,
                              size: 20,
                            ),
                          ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _FeatureIcon extends StatelessWidget {
  const _FeatureIcon(this.label, this.icon, {this.asset});

  final String label;
  final IconData icon;
  final String? asset;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return Tooltip(
      message: label,
      child: Padding(
        padding: const EdgeInsets.only(right: 2),
        child: DecoratedBox(
          decoration: BoxDecoration(
            color: colors.primaryContainer,
            borderRadius: BorderRadius.circular(7),
          ),
          child: Padding(
            padding: const EdgeInsets.all(2),
            child: asset == null
                ? Icon(icon, size: 16, color: colors.primary)
                : _StoreIcon(asset!, size: 16, color: colors.primary),
          ),
        ),
      ),
    );
  }
}

class _StoreIcon extends StatelessWidget {
  const _StoreIcon(this.name, {this.size = 21, this.color});

  final String name;
  final double size;
  final Color? color;

  @override
  Widget build(BuildContext context) => Image.asset(
    'assets/storefront/features/icons/$name.webp',
    width: size,
    height: size,
    color: color ?? IconTheme.of(context).color,
    excludeFromSemantics: true,
  );
}
