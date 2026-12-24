import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../state/app_state.dart';
import '../theme/lily_theme.dart';

const lilyBrandMark = 'assets/storefront/brand-mark.png';

class LilyLogo extends StatelessWidget {
  const LilyLogo({super.key});

  @override
  Widget build(BuildContext context) {
    final theme = context.select<AppState, LilyTheme>((state) => state.theme);
    return FittedBox(
      fit: BoxFit.scaleDown,
      alignment: Alignment.centerLeft,
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          ShaderMask(
            blendMode: BlendMode.srcIn,
            shaderCallback: (bounds) => LinearGradient(
              colors: theme.markColors,
              begin: Alignment.bottomLeft,
              end: Alignment.topRight,
            ).createShader(bounds),
            child: Image.asset(lilyBrandMark,
                width: 38, height: 38, excludeFromSemantics: true),
          ),
          const SizedBox(width: 6),
          Text(
            'Lily',
            style: TextStyle(
              color: theme.headerText,
              fontSize: 34,
              fontWeight: FontWeight.w800,
              letterSpacing: -1.5,
              height: 1.2,
            ),
          ),
        ],
      ),
    );
  }
}
