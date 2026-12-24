import 'storefront_product.dart';

class Device {
  final int id;
  final int? generation;
  final String serial;
  final String? name;
  final String model;
  final String? modelKey;
  final String? modelName;
  final String? themeKey;
  final String? imageKey;
  final String status;
  final bool online;
  final DateTime? lastSeen;
  final String? firmware;
  final int? wifiRssi;
  final int? freeStorage;
  final bool lightEnabled;
  final int brightness;
  final int r;
  final int g;
  final int b;
  final bool audioLoaded;
  final bool audioPlaying;
  final int volume;
  final int? homeId;
  final int? roomId;
  final int? deviceTypeId;
  final String? deviceTypeKey;
  final String? deviceTypeName;
  final List<String> capabilities;
  final Map<String, dynamic> genericState;

  Device({
    required this.id,
    this.generation,
    required this.serial,
    required this.name,
    required this.model,
    this.modelKey,
    this.modelName,
    this.themeKey,
    this.imageKey,
    required this.status,
    required this.online,
    required this.lastSeen,
    required this.firmware,
    required this.wifiRssi,
    required this.freeStorage,
    required this.lightEnabled,
    required this.brightness,
    required this.r,
    required this.g,
    required this.b,
    required this.audioLoaded,
    required this.audioPlaying,
    required this.volume,
    required this.homeId,
    required this.roomId,
    required this.deviceTypeId,
    required this.deviceTypeKey,
    required this.deviceTypeName,
    required this.capabilities,
    required this.genericState,
  });

  factory Device.fromJson(Map<String, dynamic> json) {
    final light = (json['light'] as Map?)?.cast<String, dynamic>() ?? {};
    final audio = (json['audio'] as Map?)?.cast<String, dynamic>() ?? {};
    final smart = (json['smart_home'] as Map?)?.cast<String, dynamic>() ?? {};
    final rawCaps = smart['capabilities'] as List<dynamic>? ?? const [];

    return Device(
      id: json['id'] as int,
      generation: json['generation'] as int?,
      serial: json['serial_number'] as String,
      name: json['name'] as String?,
      model: json['model'] as String? ?? 'LILY-V1',
      modelKey: smart['model_key'] as String?,
      modelName: smart['model_name'] as String?,
      themeKey: smart['theme_key'] as String?,
      imageKey: smart['image_key'] as String?,
      status: json['status'] as String? ?? 'OFFLINE',
      online: json['status'] == 'RESET_PENDING'
          ? false
          : (json['online'] as bool? ?? false),
      lastSeen: json['last_seen'] == null
          ? null
          : DateTime.tryParse(json['last_seen'].toString()),
      firmware: json['firmware_version'] as String?,
      wifiRssi: json['wifi_rssi'] as int?,
      freeStorage: json['free_storage'] as int?,
      lightEnabled: light['enabled'] as bool? ?? false,
      brightness: light['brightness'] as int? ?? 100,
      r: light['r'] as int? ?? 255,
      g: light['g'] as int? ?? 255,
      b: light['b'] as int? ?? 255,
      audioLoaded: audio['loaded'] as bool? ?? false,
      audioPlaying: audio['playing'] as bool? ?? false,
      volume: audio['volume'] as int? ?? 50,
      homeId: smart['home_id'] as int?,
      roomId: smart['room_id'] as int?,
      deviceTypeId: smart['device_type_id'] as int?,
      deviceTypeKey: smart['device_type_key']?.toString(),
      deviceTypeName: smart['device_type_name']?.toString(),
      capabilities: rawCaps.map((e) => e.toString()).toList(),
      genericState:
          (json['generic_state'] as Map?)?.cast<String, dynamic>() ?? {},
    );
  }

  String get displayName =>
      name?.trim().isNotEmpty == true ? name! : catalogName;
  String get catalogName =>
      modelName ??
      switch (modelKey ?? model.toLowerCase()) {
        'lily_led_strip' || 'lily led strip' => 'Lily Light',
        'lily_v2' || 'lily v2' || 'lily-v2' => 'Lily Light + Speaker',
        _ => deviceTypeName ?? model,
      };
  Iterable<String> get storefrontIdentities => [
        imageKey,
        modelKey,
        modelName,
        model,
        deviceTypeKey,
        deviceTypeName,
        name
      ]
          .whereType<String>()
          .map(StorefrontProduct.identityKey)
          .where((key) => key.isNotEmpty);

  String? get appearanceKey {
    if (themeKey != null) return themeKey;
    return switch (modelKey ?? model.toLowerCase()) {
      'lily_led_strip' ||
      'lily led strip' ||
      'lily_v2' ||
      'lily v2' ||
      'lily-v2' =>
        'kids',
      _ => null,
    };
  }

  String? get productImageKey =>
      imageKey ??
      switch (modelKey ?? model.toLowerCase()) {
        'lily_led_strip' || 'lily led strip' => 'lily-light',
        'lily_v2' || 'lily v2' || 'lily-v2' => 'lily-speaker',
        _ => null,
      };

  bool hasCapability(String capability) => capabilities.contains(capability);
  bool get supportsLight => hasCapability('light');
  bool get supportsAudio => hasCapability('audio');
  String? get currentTrackTitle {
    final title = (genericState['audio'] is Map
            ? genericState['audio']['title']?.toString()
            : null) ??
        genericState['current_track_title']?.toString();
    return title?.trim().isNotEmpty == true ? title : null;
  }

  Map get audioState =>
      genericState['audio'] is Map ? genericState['audio'] as Map : const {};
  bool get streamAvailable => audioState['stream_available'] == true;
  bool get audioDownloading => audioState['downloading'] == true;
  String get audioSource => audioState['source']?.toString() ?? 'local';
  String? get audioError => audioState['error']?.toString();
  Map<String, dynamic> toJson() => {
        'id': id,
        'generation': generation,
        'serial_number': serial,
        'name': name,
        'model': model,
        'status': status,
        'online': online,
        'last_seen': lastSeen?.toIso8601String(),
        'firmware_version': firmware,
        'wifi_rssi': wifiRssi,
        'free_storage': freeStorage,
        'light': {
          'enabled': lightEnabled,
          'brightness': brightness,
          'r': r,
          'g': g,
          'b': b
        },
        'audio': {
          'loaded': audioLoaded,
          'playing': audioPlaying,
          'volume': volume
        },
        'smart_home': {
          'home_id': homeId,
          'room_id': roomId,
          'device_type_id': deviceTypeId,
          'device_type_key': deviceTypeKey,
          'device_type_name': deviceTypeName,
          'model_key': modelKey,
          'model_name': modelName,
          'theme_key': themeKey,
          'image_key': imageKey,
          'capabilities': capabilities
        },
        'generic_state': genericState,
      };
}
