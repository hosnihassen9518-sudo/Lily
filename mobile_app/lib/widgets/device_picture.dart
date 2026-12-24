import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../models/device.dart';
import '../models/storefront_product.dart';
import '../state/app_state.dart';

class DevicePicture extends StatelessWidget {
  const DevicePicture({super.key, required this.device});

  final Device device;

  @override
  Widget build(BuildContext context) {
    final product = context.watch<AppState?>()?.storefrontProduct(device);
    final slug = product?.sku ??
        device.storefrontIdentities
            .where((sku) => StorefrontProduct.photoAsset(sku) != null)
            .firstOrNull;
    final photo = StorefrontProduct.photoAsset(slug);
    final alignment =
        slug == 'custom-plaque' ? const Alignment(.70, 0) : Alignment.topCenter;
    final fallback = photo == null
        ? _legacyPicture()
        : Image.asset(photo,
            alignment: alignment,
            fit: BoxFit.cover,
            width: double.infinity,
            semanticLabel: product?.name ?? device.catalogName);
    final remoteImage = product?.image;
    if (remoteImage == null) return fallback;
    return Image.network(
      remoteImage.toString(),
      alignment: alignment,
      fit: BoxFit.cover,
      width: double.infinity,
      semanticLabel: product!.name,
      frameBuilder: (context, child, frame, synchronous) =>
          frame == null ? fallback : child,
      errorBuilder: (_, error, stackTrace) => fallback,
    );
  }

  Widget _legacyPicture() {
    final key = device.productImageKey;
    final speaker = switch (key) {
      'lily-speaker' || 'gaming-speaker' => true,
      'lily-light' || 'gaming-light' => false,
      _ => device.supportsAudio,
    };
    final gaming = key == 'gaming-light' ||
        key == 'gaming-speaker' ||
        (key != 'lily-light' &&
            key != 'lily-speaker' &&
            device.appearanceKey == 'gaming');
    final light = key == 'lily-light' || device.supportsLight;
    if (gaming || (!speaker && !light)) {
      return Semantics(
        image: true,
        label: device.catalogName,
        child: ColoredBox(
          color: gaming ? const Color(0xFF1C2B47) : const Color(0xFFE8E3F4),
          child: Center(
            child: Icon(
              gaming
                  ? (speaker ? Icons.speaker : Icons.lightbulb)
                  : Icons.devices_other,
              color: gaming ? const Color(0xFF75E9DD) : const Color(0xFF614B94),
              size: 48,
            ),
          ),
        ),
      );
    }
    return Semantics(
      image: true,
      label: speaker ? 'Lily nightlight with speaker' : 'Lily nightlight',
      excludeSemantics: true,
      child: ColoredBox(
        color: const Color(0xFFB7A8F0),
        child: Image.asset(
          speaker
              ? 'assets/branding/lily_speaker.png'
              : 'assets/branding/lily_cloud.png',
          fit: speaker ? BoxFit.contain : BoxFit.cover,
        ),
      ),
    );
  }
}
