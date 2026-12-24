class StorefrontProduct {
  const StorefrontProduct(
      {required this.sku, required this.name, required this.theme, this.image});

  final String sku, name, theme;
  final Uri? image;

  factory StorefrontProduct.fromJson(Map<String, dynamic> json) {
    final parsed = Uri.tryParse(json['image_url'] as String? ?? '');
    final image = parsed != null &&
            parsed.hasAuthority &&
            parsed.userInfo.isEmpty &&
            (parsed.scheme == 'https' || parsed.scheme == 'http')
        ? parsed
        : null;
    return StorefrontProduct(
        sku: json['sku'] as String,
        name: json['name'] as String,
        theme: json['theme'] as String,
        image: image);
  }

  static const photos = {
    'pip-bunny': 'pip-bunny-photo',
    'dozy-bear': 'dozy-bear-photo',
    'pip-blossom': 'pip-blossom-photo',
    'prism-tower': 'prism-tower-photo',
    'pulse-bars': 'pulse-bars-photo',
    'fold-vase': 'fold-vase-photo',
    'color-quest': 'color-quest-photo',
    'pattern-stack': 'pattern-stack-photo',
  };

  static String? photoAsset(String? sku) {
    if (sku == 'custom-plaque') return 'assets/storefront/themes/birthday.webp';
    final photo = photos[sku];
    return photo == null ? null : 'assets/storefront/products/$photo.webp';
  }

  static String identityKey(String value) {
    final key = normalize(value);
    return aliases[key] ?? key;
  }

  static String normalize(String value) =>
      value.trim().toLowerCase().replaceAll(RegExp(r'[^a-z0-9]+'), '-');

  static const aliases = {
    'pip-bunny-lamp': 'pip-bunny',
    'dozy-bear-lamp': 'dozy-bear',
    'pip-blossom-lamp': 'pip-blossom',
    'prism-rgb-tower': 'prism-tower',
    'pulse-rgb-light-bars': 'pulse-bars',
    'fold-vase-lamp': 'fold-vase',
    'custom-birthday-lightbox': 'custom-plaque',
  };
}
