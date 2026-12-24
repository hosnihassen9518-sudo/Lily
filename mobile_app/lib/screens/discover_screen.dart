import 'package:flutter/material.dart';
import '../config.dart';
import '../theme/lily_theme.dart';
import 'storefront_view.dart'
    if (dart.library.js_interop) 'storefront_view_web.dart';

class DiscoverScreen extends StatelessWidget {
  const DiscoverScreen({super.key, required this.theme, required this.active});

  final LilyTheme theme;
  final bool active;

  @override
  Widget build(BuildContext context) => StorefrontView(
        active: active,
        uri: Uri.parse(AppConfig.storefrontBaseUrl).resolve('/').replace(
          queryParameters: {'theme': theme.storeId},
        ),
      );
}
