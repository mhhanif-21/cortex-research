// Menggambar logo Cortex dari dua busur dan titik pada SVG desain asli.
import 'dart:math' as math;
import 'package:flutter/material.dart';
import '../theme/app_theme_tokens.dart';

/// Logo vektor yang mengikuti kontras palet aplikasi tanpa aset jaringan.
class CortexMark extends StatelessWidget {
  /// Menetapkan ukuran serta warna opsional untuk permukaan bermerek.
  const CortexMark({super.key, this.size = 48, this.color, this.dotColor});
  final double size;
  final Color? color;
  final Color? dotColor;

  /// Menyediakan nama aksesibel dan kanvas dengan rasio SVG asli.
  @override
  Widget build(BuildContext context) => Semantics(
    label: 'Cortex Research logo',
    image: true,
    child: SizedBox.square(
      dimension: size,
      child: CustomPaint(
        painter: _CortexMarkPainter(
          color ?? context.appThemeTokens.copper,
          dotColor ?? context.appThemeTokens.steelText,
        ),
      ),
    ),
  );
}

/// Melukis geometri viewBox 120 tanpa menggantungkan aplikasi pada folder docs.
class _CortexMarkPainter extends CustomPainter {
  const _CortexMarkPainter(this.color, this.dotColor);
  final Color color;
  final Color dotColor;

  /// Mempertahankan radius, ujung bulat dan sudut bukaan logo sumber.
  @override
  void paint(Canvas canvas, Size size) {
    canvas.scale(size.width / 120, size.height / 120);
    final stroke = Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = 9
      ..strokeCap = StrokeCap.round;
    for (final radius in [46.0, 24.0]) {
      canvas.drawArc(
        Rect.fromCircle(center: const Offset(60, 60), radius: radius),
        42 * math.pi / 180,
        276 * math.pi / 180,
        false,
        stroke,
      );
    }
    canvas.drawCircle(const Offset(60, 60), 5, Paint()..color = dotColor);
  }

  /// Menggambar ulang hanya ketika warna merek berubah.
  @override
  bool shouldRepaint(_CortexMarkPainter oldDelegate) =>
      color != oldDelegate.color || dotColor != oldDelegate.dotColor;
}
