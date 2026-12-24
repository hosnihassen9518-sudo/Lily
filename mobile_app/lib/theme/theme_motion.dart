import 'dart:math' as math;
import 'package:flutter/material.dart';

class ThemeMotion extends StatefulWidget {
  const ThemeMotion(
      {super.key,
      required this.gaming,
      required this.birthday,
      required this.child});

  final bool gaming, birthday;
  final Widget child;

  @override
  State<ThemeMotion> createState() => _ThemeMotionState();
}

class _ThemeMotionState extends State<ThemeMotion>
    with SingleTickerProviderStateMixin {
  late final AnimationController _phase = AnimationController(
    vsync: this,
    duration: const Duration(seconds: 9),
  );
  bool _reduceMotion = false;

  void _updateMotion() {
    if ((widget.gaming || widget.birthday) && !_reduceMotion) {
      if (!_phase.isAnimating) _phase.repeat();
    } else {
      _phase.stop();
    }
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _reduceMotion = MediaQuery.disableAnimationsOf(context);
    _updateMotion();
  }

  @override
  void didUpdateWidget(covariant ThemeMotion oldWidget) {
    super.didUpdateWidget(oldWidget);
    _updateMotion();
  }

  @override
  void dispose() {
    _phase.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => _GamingMotion(
        phase: widget.gaming ? _phase : null,
        child: Stack(fit: StackFit.expand, children: [
          widget.child,
          if (widget.birthday)
            IgnorePointer(
                child: RepaintBoundary(
              child: CustomPaint(painter: _ConfettiPainter(_phase)),
            )),
        ]),
      );
}

class _GamingMotion extends InheritedWidget {
  const _GamingMotion({required this.phase, required super.child});
  final Animation<double>? phase;

  @override
  bool updateShouldNotify(_GamingMotion oldWidget) => oldWidget.phase != phase;
}

class RgbOutline extends StatelessWidget {
  const RgbOutline({
    super.key,
    this.radius = 24,
    this.borderRadius,
    required this.child,
  });

  final double radius;
  final BorderRadius? borderRadius;
  final Widget child;

  static Widget button(
      BuildContext context, Set<WidgetState> states, Widget? child) {
    return states.contains(WidgetState.disabled)
        ? child ?? const SizedBox()
        : RgbOutline(radius: 24, child: child ?? const SizedBox());
  }

  @override
  Widget build(BuildContext context) {
    final phase =
        context.dependOnInheritedWidgetOfExactType<_GamingMotion>()?.phase;
    return phase == null
        ? child
        : CustomPaint(
            foregroundPainter: _RgbPainter(
                phase, borderRadius ?? BorderRadius.circular(radius)),
            child: child,
          );
  }
}

class _RgbPainter extends CustomPainter {
  _RgbPainter(this.phase, this.borderRadius) : super(repaint: phase);
  final Animation<double> phase;
  final BorderRadius borderRadius;

  @override
  void paint(Canvas canvas, Size size) {
    if (size.width < 5 || size.height < 5) return;
    final rect = (Offset.zero & size).deflate(1.5);
    final shape = borderRadius.toRRect(rect);
    final shader = SweepGradient(
      transform: GradientRotation(2 * math.pi * phase.value),
      colors: const [
        Color(0xff32ffd8),
        Color(0xff679dff),
        Color(0xffe575ff),
        Color(0xffff6d98),
        Color(0xffd7ff70),
        Color(0xff32ffd8),
      ],
    ).createShader(rect);
    canvas.drawRRect(
        shape,
        Paint()
          ..shader = shader
          ..style = PaintingStyle.stroke
          ..strokeWidth = 2);
  }

  @override
  bool shouldRepaint(_RgbPainter oldDelegate) =>
      oldDelegate.phase != phase || oldDelegate.borderRadius != borderRadius;
}

class _ConfettiPainter extends CustomPainter {
  _ConfettiPainter(this.phase) : super(repaint: phase);
  final Animation<double> phase;

  @override
  void paint(Canvas canvas, Size size) {
    final paint = Paint();
    const colors = [
      Color(0xfff54c9a),
      Color(0xff00afbe),
      Color(0xffffa829),
      Color(0xff8056f5),
      Color(0xff45bf76)
    ];
    for (var i = 0; i < 38; i++) {
      final time = phase.value + i * .071;
      final x =
          size.width * ((i * .618) % 1) + 10 * math.sin(time * 2 * math.pi);
      final y = size.height * (time % 1);
      paint.color = colors[i % colors.length].withValues(alpha: .56);
      canvas.save();
      canvas.translate(x, y);
      canvas.rotate(time * 2 * math.pi);
      canvas.drawRRect(
          RRect.fromRectAndRadius(
            Rect.fromCenter(
                center: Offset.zero, width: 3 + i % 4, height: 7 + i % 5),
            const Radius.circular(1.5),
          ),
          paint);
      canvas.restore();
    }
  }

  @override
  bool shouldRepaint(_ConfettiPainter oldDelegate) =>
      oldDelegate.phase != phase;
}
