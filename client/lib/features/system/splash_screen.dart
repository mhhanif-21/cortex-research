// Menyediakan splash bermerek sebagai state loading bootstrap runtime.
// Widget tidak memakai durasi tetap dan tidak menahan perpindahan layar aplikasi.

import 'dart:math' as math;
import '../../core/branding/cortex_brand.dart';

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';

/// Widget loading bermerek yang tampil selama bootstrap runtime.
class SplashScreen extends StatelessWidget {
  /// Membuat splash dengan pesan status opsional.
  const SplashScreen({super.key, this.message});

  /// Pesan status opsional yang menjelaskan tahap bootstrap.
  final String? message;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final note = message;
    return Scaffold(
      key: const ValueKey('system-splash'),
      backgroundColor: tokens.background,
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.symmetric(horizontal: 32, vertical: 24),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: <Widget>[
                const CortexMark(size: 96),
                const SizedBox(height: 20),
                _BrandWordmark(
                  first: 'Cortex',
                  second: 'Research',
                  color: tokens.ink,
                  accent: tokens.copper,
                ),
                const SizedBox(height: 32),
                _BrandRing(
                  ringColor: tokens.borderStrong,
                  accentColor: tokens.copper,
                ),
                if (note != null && note.isNotEmpty) ...<Widget>[
                  const SizedBox(height: 20),
                  Text(
                    note,
                    textAlign: TextAlign.center,
                    style: TextStyle(fontSize: 13, color: tokens.inkSoft),
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// Wordmark bermerek dua baris dengan aksen warna tema.
class _BrandWordmark extends StatelessWidget {
  const _BrandWordmark({
    required this.first,
    required this.second,
    required this.color,
    required this.accent,
  });

  final String first;
  final String second;
  final Color color;
  final Color accent;

  @override
  Widget build(BuildContext context) {
    final base = TextStyle(
      fontFamily: 'Newsreader',
      fontSize: 48,
      height: 1.05,
      fontWeight: FontWeight.w700,
      letterSpacing: -0.6,
    );
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        Text(first, style: base.copyWith(color: color)),
        Text(second, style: base.copyWith(color: accent)),
      ],
    );
  }
}

/// Cincin merek statis yang menandakan proses bootstrap sedang berjalan.
class _BrandRing extends StatelessWidget {
  const _BrandRing({required this.ringColor, required this.accentColor});

  static const _size = 28.0;

  final Color ringColor;
  final Color accentColor;

  @override
  Widget build(BuildContext context) {
    return SizedBox.square(
      dimension: _size,
      child: CustomPaint(
        painter: _BrandRingPainter(
          ringColor: ringColor,
          accentColor: accentColor,
        ),
      ),
    );
  }
}

/// Melukis cincin merek dengan busur aksen tanpa animasi.
class _BrandRingPainter extends CustomPainter {
  const _BrandRingPainter({required this.ringColor, required this.accentColor});

  final Color ringColor;
  final Color accentColor;

  @override
  void paint(Canvas canvas, Size size) {
    const stroke = 2.4;
    final center = size.center(Offset.zero);
    final radius = (size.shortestSide - stroke) / 2;
    final ring = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = stroke
      ..color = ringColor;
    canvas.drawCircle(center, radius, ring);
    final accent = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = stroke
      ..strokeCap = StrokeCap.round
      ..color = accentColor;
    canvas.drawArc(
      Rect.fromCircle(center: center, radius: radius),
      -math.pi / 2,
      math.pi / 2,
      false,
      accent,
    );
  }

  @override
  bool shouldRepaint(_BrandRingPainter oldDelegate) =>
      oldDelegate.ringColor != ringColor ||
      oldDelegate.accentColor != accentColor;
}
