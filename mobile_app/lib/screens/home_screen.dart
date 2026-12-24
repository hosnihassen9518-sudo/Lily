import 'dart:async';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../theme/theme_motion.dart';
import 'discover_screen.dart';
import '../models/device.dart';
import '../state/app_state.dart';
import '../theme/lily_theme.dart';
import '../widgets/device_card.dart';
import '../widgets/backend_settings_button.dart';
import '../widgets/lily_logo.dart';
import 'home_management_screen.dart';
import 'music_screen.dart';
import 'widget_settings_screen.dart';
import 'pair_device_screen.dart';

class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  Timer? timer;
  static const discoverIndex = 4;
  int index = 0;
  bool _visitedStore = false;

  @override
  void initState() {
    super.initState();
    timer = Timer.periodic(
      const Duration(seconds: 15),
      (timer) {
        final state = context.read<AppState>();
        if (timer.tick % 4 == 0) unawaited(state.refreshStorefront());
        unawaited(state.refresh().catchError((Object _) {}));
      },
    );
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) unawaited(context.read<AppState>().refreshStorefront());
    });
  }

  @override
  void dispose() {
    timer?.cancel();
    super.dispose();
  }

  Widget _deviceGrid(BuildContext context, List<Device> devices) {
    if (devices.isEmpty) return const SizedBox.shrink();
    return LayoutBuilder(builder: (context, constraints) {
      const gap = 12.0;
      final columns = ((constraints.maxWidth + gap) / (180 + gap))
          .floor()
          .clamp(constraints.maxWidth >= 280 ? 2 : 1, 5);
      final cardWidth = (constraints.maxWidth - gap * (columns - 1)) / columns;
      return Wrap(
        spacing: gap,
        runSpacing: gap,
        children: [
          for (final device in devices)
            SizedBox(
              width: cardWidth,
              child: DeviceCard(
                key: ValueKey((device.id, device.generation)),
                device: device,
              ),
            ),
        ],
      );
    });
  }

  Widget _roomSection(
      BuildContext context, String title, List<Device> devices) {
    if (devices.isEmpty) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(bottom: 22),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Icon(Icons.meeting_room_outlined, size: 20),
              const SizedBox(width: 7),
              Expanded(
                  child: Text(title,
                      style: Theme.of(context)
                          .textTheme
                          .titleMedium
                          ?.copyWith(fontWeight: FontWeight.w800))),
              const SizedBox(width: 8),
              Text('${devices.length}',
                  style: TextStyle(color: Colors.grey.shade600)),
            ],
          ),
          const SizedBox(height: 10),
          _deviceGrid(context, devices),
        ],
      ),
    );
  }

  Widget _devicesPage(BuildContext context) {
    final state = context.watch<AppState>();
    final sections = <Widget>[];
    for (final home in state.homes) {
      final homeDevices =
          state.devices.where((d) => d.homeId == home.id).toList();
      if (homeDevices.isEmpty) continue;
      sections.add(
        Padding(
          padding: const EdgeInsets.only(bottom: 10),
          child: Text(home.name,
              style: Theme.of(context)
                  .textTheme
                  .headlineSmall
                  ?.copyWith(fontWeight: FontWeight.w800)),
        ),
      );
      final rooms = state.rooms.where((r) => r.homeId == home.id).toList();
      for (final room in rooms) {
        sections.add(_roomSection(context, room.name,
            homeDevices.where((d) => d.roomId == room.id).toList()));
      }
      sections.add(_roomSection(context, 'No room',
          homeDevices.where((d) => d.roomId == null).toList()));
    }
    final unassigned = state.devices.where((d) => d.homeId == null).toList();
    if (unassigned.isNotEmpty) {
      sections.add(_roomSection(context, 'Unassigned devices', unassigned));
    }

    return RefreshIndicator(
      onRefresh: () async {
        unawaited(state.refreshStorefront());
        await state.refresh();
      },
      child: ListView(
        padding: const EdgeInsets.all(16),
        physics: const AlwaysScrollableScrollPhysics(),
        children: [
          _header(context),
          const SizedBox(height: 22),
          if (state.devices.isEmpty)
            const Card(
              child: Padding(
                padding: EdgeInsets.all(24),
                child: Column(
                  children: [
                    Icon(Icons.devices_other, size: 44),
                    SizedBox(height: 10),
                    Text('No Lily device yet',
                        style: TextStyle(fontWeight: FontWeight.w800)),
                    SizedBox(height: 6),
                    Text(
                      kIsWeb
                          ? 'Use the Lily mobile app to add and provision a device.'
                          : 'Add your first Lily device and connect it to your home Wi-Fi.',
                      textAlign: TextAlign.center,
                    ),
                  ],
                ),
              ),
            )
          else
            ...sections,
          const SizedBox(height: 12),
          _discoverFooter(context),
        ],
      ),
    );
  }

  Widget _discoverFooter(BuildContext context) {
    final theme = context.watch<AppState>().theme;
    final shape =
        RoundedRectangleBorder(borderRadius: BorderRadius.circular(20));
    return RgbOutline(
      radius: 20,
      child: Material(
        shape: shape,
        clipBehavior: Clip.antiAlias,
        child: Ink(
          decoration: BoxDecoration(gradient: theme.header),
          child: InkWell(
            key: const ValueKey('discover-more-footer'),
            onTap: () => _selectDestination(discoverIndex),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 22),
              child: Row(children: [
                const Flexible(child: LilyLogo()),
                const SizedBox(width: 14),
                Expanded(
                  child: Text('Discover more',
                      textAlign: TextAlign.end,
                      style: Theme.of(context).textTheme.titleMedium?.copyWith(
                          color: theme.headerText,
                          fontWeight: FontWeight.w800)),
                ),
                const SizedBox(width: 6),
                Icon(Icons.arrow_forward_rounded,
                    color: theme.headerText, size: 20),
              ]),
            ),
          ),
        ),
      ),
    );
  }

  Widget _header(BuildContext context) {
    final state = context.watch<AppState>();
    final theme = state.theme;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      RgbOutline(
          child: Container(
        decoration: BoxDecoration(
          color: theme.hero,
          borderRadius: BorderRadius.circular(24),
        ),
        clipBehavior: Clip.antiAlias,
        child: Stack(
          children: [
            Positioned.fill(
              child: Image.asset(theme.image,
                  fit: BoxFit.cover,
                  alignment: Alignment.centerRight,
                  excludeFromSemantics: true),
            ),
            Positioned.fill(
              child: DecoratedBox(
                decoration: BoxDecoration(
                    gradient: LinearGradient(
                  colors: [
                    theme.hero,
                    theme.hero.withValues(alpha: .93),
                    theme.hero.withValues(alpha: 0)
                  ],
                  stops: const [0, .39, .87],
                )),
              ),
            ),
            ConstrainedBox(
              constraints: const BoxConstraints(minHeight: 172),
              child: Align(
                alignment: Alignment.centerLeft,
                child: Padding(
                  padding: const EdgeInsets.all(18),
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 155),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(theme.label,
                            style: TextStyle(
                              color: theme == LilyTheme.gaming
                                  ? Colors.white
                                  : theme.ink,
                              fontWeight: FontWeight.w700,
                            )),
                        const SizedBox(height: 8),
                        Text(theme.headline,
                            style: Theme.of(context)
                                .textTheme
                                .headlineSmall
                                ?.copyWith(
                                  color: theme == LilyTheme.gaming
                                      ? Colors.white
                                      : theme.ink,
                                  fontWeight: FontWeight.w800,
                                )),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ],
        ),
      )),
      if (state.offline) ...[
        const SizedBox(height: 12),
        const Text('Showing saved configuration. Pull down to reconnect.')
      ],
      const SizedBox(height: 20),
      Row(children: [
        Expanded(
            child: Text('My devices',
                style: Theme.of(context)
                    .textTheme
                    .titleLarge
                    ?.copyWith(fontWeight: FontWeight.w800))),
        if (!kIsWeb)
          FilledButton.icon(
              onPressed: _addDevice,
              icon: const Icon(Icons.add),
              label: const Text('Add'))
      ]),
    ]);
  }

  bool _savingTheme = false;

  Future<void> _changeTheme(String value) async {
    if (_savingTheme) return;
    setState(() => _savingTheme = true);
    try {
      await context
          .read<AppState>()
          .setThemePreference(LilyTheme.fromPreference(value));
    } catch (_) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Could not save your theme.')),
      );
    } finally {
      if (mounted) setState(() => _savingTheme = false);
    }
  }

  Future<void> _addDevice() async {
    final added = await Navigator.of(context).push<bool>(
        MaterialPageRoute(builder: (_) => const PairDeviceScreen()));
    if (!mounted) return;
    if (added == true) {
      setState(() => index = 0);
      ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Device added successfully')));
    }
  }

  Widget _accountPage(BuildContext context) {
    final state = context.watch<AppState>();
    return ListView(
      padding: const EdgeInsets.all(24),
      children: [
        Text(state.profile?['email']?.toString() ?? '',
            style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: 14),
        InputDecorator(
          decoration: const InputDecoration(labelText: 'App theme'),
          child: DropdownButtonHideUnderline(
            child: DropdownButton<String>(
              value: state.themePreference?.name ?? 'automatic',
              isExpanded: true,
              onChanged: _savingTheme
                  ? null
                  : (value) {
                      if (value != null) _changeTheme(value);
                    },
              items: [
                const DropdownMenuItem(
                    value: 'automatic', child: Text('Automatic')),
                for (final theme in LilyTheme.values)
                  DropdownMenuItem(value: theme.name, child: Text(theme.label)),
              ],
            ),
          ),
        ),
        const SizedBox(height: 14),
        OutlinedButton.icon(
            onPressed: () => Navigator.push(
                context,
                MaterialPageRoute(
                    builder: (_) => const WidgetSettingsScreen())),
            icon: const Icon(Icons.widgets_outlined),
            label: const Text('Home-screen widgets')),
        const SizedBox(height: 14),
        OutlinedButton.icon(
            onPressed: state.logout,
            icon: const Icon(Icons.logout),
            label: const Text('Sign out')),
      ],
    );
  }

  void _selectDestination(int value) => setState(() {
        index = value;
        if (value == discoverIndex) _visitedStore = true;
      });

  @override
  Widget build(BuildContext context) {
    final pages = [
      _devicesPage(context),
      const HomeManagementScreen(),
      const MusicScreen(),
      _accountPage(context),
    ];

    final theme = context.watch<AppState>().theme;
    final browsing = index == discoverIndex;
    final body = Stack(fit: StackFit.expand, children: [
      if (!browsing) pages[index],
      if (_visitedStore)
        Offstage(
            key: const ValueKey("storefront"),
            offstage: !browsing,
            child: DiscoverScreen(theme: theme, active: browsing)),
    ]);
    const headerRadius = BorderRadius.vertical(bottom: Radius.circular(20));
    const navRadius = BorderRadius.all(Radius.circular(22));
    Widget header() => RgbOutline(
        borderRadius: headerRadius,
        child: DecoratedBox(
          decoration: BoxDecoration(gradient: theme.header),
          child: const SizedBox.expand(),
        ));

    Widget themeMenu() => PopupMenuButton<String>(
          tooltip: 'Choose app theme',
          icon: const Icon(Icons.palette_outlined),
          enabled: !_savingTheme,
          onSelected: _changeTheme,
          itemBuilder: (context) => [
            const PopupMenuItem(value: 'automatic', child: Text('Automatic')),
            for (final option in LilyTheme.values)
              PopupMenuItem(value: option.name, child: Text(option.label)),
          ],
        );

    if (kIsWeb && MediaQuery.sizeOf(context).width >= 700) {
      return Scaffold(
        appBar: AppBar(
            title: const LilyLogo(),
            shape: const RoundedRectangleBorder(borderRadius: headerRadius),
            clipBehavior: Clip.antiAlias,
            flexibleSpace: header(),
            actions: [
              if (index == 0) themeMenu(),
              IconButton(
                  tooltip: 'Home-screen widgets',
                  icon: const Icon(Icons.widgets_outlined),
                  onPressed: () => Navigator.push(
                      context,
                      MaterialPageRoute(
                          builder: (_) => const WidgetSettingsScreen()))),
              IconButton(
                  tooltip: 'Home configuration',
                  icon: const Icon(Icons.home_work_outlined),
                  onPressed: () => Navigator.push(
                      context,
                      MaterialPageRoute(
                          builder: (_) => const HomeManagementScreen()))),
              const BackendSettingsButton()
            ]),
        body: Row(
          children: [
            NavigationRail(
              extended: MediaQuery.sizeOf(context).width > 1050,
              selectedIndex: index,
              onDestinationSelected: _selectDestination,
              destinations: const [
                NavigationRailDestination(
                    icon: Icon(Icons.devices_outlined),
                    selectedIcon: Icon(Icons.devices),
                    label: Text('My devices')),
                NavigationRailDestination(
                    icon: Icon(Icons.home_work_outlined),
                    selectedIcon: Icon(Icons.home_work),
                    label: Text('Homes & rooms')),
                NavigationRailDestination(
                    icon: Icon(Icons.library_music_outlined),
                    selectedIcon: Icon(Icons.library_music),
                    label: Text('Music')),
                NavigationRailDestination(
                    icon: Icon(Icons.person_outline),
                    selectedIcon: Icon(Icons.person),
                    label: Text('Profile')),
                NavigationRailDestination(
                    icon: Icon(Icons.storefront_outlined),
                    label: Text('Discover more')),
              ],
            ),
            const VerticalDivider(width: 1),
            Expanded(child: body),
          ],
        ),
      );
    }

    return Scaffold(
      appBar: AppBar(
          title: const LilyLogo(),
          shape: const RoundedRectangleBorder(borderRadius: headerRadius),
          clipBehavior: Clip.antiAlias,
          flexibleSpace: header(),
          actions: [
            if (index == 0) themeMenu(),
            IconButton(
                tooltip: 'Home configuration',
                icon: const Icon(Icons.home_work_outlined),
                onPressed: () => Navigator.push(
                    context,
                    MaterialPageRoute(
                        builder: (_) => const HomeManagementScreen()))),
            const BackendSettingsButton()
          ]),
      body: body,
      bottomNavigationBar: SafeArea(
        top: false,
        minimum: const EdgeInsets.fromLTRB(10, 0, 10, 6),
        child: ClipRRect(
          borderRadius: navRadius,
          child: RgbOutline(
            borderRadius: navRadius,
            child: NavigationBar(
              height:
                  80 + (MediaQuery.textScalerOf(context).scale(14) - 14) * 3,
              selectedIndex: index,
              onDestinationSelected: _selectDestination,
              destinations: const [
                NavigationDestination(
                    icon: Icon(Icons.devices_outlined),
                    selectedIcon: Icon(Icons.devices),
                    label: 'Devices'),
                NavigationDestination(
                    icon: Icon(Icons.home_work_outlined),
                    selectedIcon: Icon(Icons.home_work),
                    label: 'Home'),
                NavigationDestination(
                    icon: Icon(Icons.library_music_outlined),
                    selectedIcon: Icon(Icons.library_music),
                    label: 'Music'),
                NavigationDestination(
                    icon: Icon(Icons.person_outline),
                    selectedIcon: Icon(Icons.person),
                    label: 'Profile'),
                NavigationDestination(
                    icon: Icon(Icons.storefront_outlined),
                    selectedIcon: Icon(Icons.storefront),
                    label: 'Discover more'),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
