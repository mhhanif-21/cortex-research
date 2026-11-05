// Menggambar monogram C dan R dari acuan logo-fix dengan warna tema aktif.
import 'dart:math' as math;
import 'package:flutter/material.dart';
import '../theme/app_theme_tokens.dart';

/// Logo vektor yang mengikuti kontras palet aplikasi tanpa aset jaringan.
class CortexMark extends StatelessWidget {
  /// Menetapkan ukuran serta warna opsional untuk permukaan bermerek.
  const CortexMark({super.key, this.size = 48, this.color, this.detailColor});
  final double size;
  final Color? color;
  final Color? detailColor;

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
          detailColor ?? context.appThemeTokens.steelText,
        ),
      ),
    ),
  );
}

/// Melukis geometri viewBox 120 tanpa menggantungkan aplikasi pada folder docs.
class _CortexMarkPainter extends CustomPainter {
  const _CortexMarkPainter(this.color, this.detailColor);
  final Color color;
  final Color detailColor;

  /// Mempertahankan radius, ujung bulat dan sudut bukaan logo sumber.
  @override
  void paint(Canvas canvas, Size size) {
    canvas.scale(size.width / 120, size.height / 120);
    final stroke = Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = size.width <= 32 ? 10 : 8
      ..strokeCap = StrokeCap.round;
    canvas.drawArc(
      Rect.fromCircle(center: const Offset(60, 60), radius: 50),
      42 * math.pi / 180,
      276 * math.pi / 180,
      false,
      stroke,
    );
    final letter = Path()
      ..moveTo(48, 33)
      ..lineTo(48, 87)
      ..moveTo(48, 33)
      ..lineTo(56, 33)
      ..arcToPoint(const Offset(56, 60), radius: const Radius.circular(13.5))
      ..lineTo(48, 60)
      ..moveTo(57, 60)
      ..lineTo(77, 87);
    canvas.drawPath(
      letter,
      Paint()
        ..color = detailColor
        ..style = PaintingStyle.stroke
        ..strokeWidth = size.width <= 32 ? 10 : 8
        ..strokeCap = StrokeCap.round
        ..strokeJoin = StrokeJoin.round,
    );
  }

  /// Menggambar ulang hanya ketika warna merek berubah.
  @override
  bool shouldRepaint(_CortexMarkPainter oldDelegate) =>
      color != oldDelegate.color || detailColor != oldDelegate.detailColor;
}

/// Identitas ringkas untuk header tab utama tanpa menggandakan judul halaman.
class CortexBrandHeader extends StatelessWidget {
  /// Membuat logo dan wordmark satu baris dengan skala turun pada layar sempit.
  const CortexBrandHeader({super.key});

  /// Menjaga ukuran ikon tetap dan wordmark terbaca tanpa pemotongan kata.
  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Row(
      children: [
        const ExcludeSemantics(child: CortexMark(size: 28)),
        const SizedBox(width: 8),
        Flexible(
          child: FittedBox(
            fit: BoxFit.scaleDown,
            alignment: Alignment.centerLeft,
            child: Text(
              'Cortex Research',
              maxLines: 1,
              style: Theme.of(context).textTheme.titleMedium?.copyWith(
                fontSize: 17,
                fontWeight: FontWeight.w600,
                color: tokens.ink,
              ),
            ),
          ),
        ),
      ],
    );
  }
}
