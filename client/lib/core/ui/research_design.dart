// Menyatukan kartu, metadata dan heading editorial dari acuan redesign.
import 'package:flutter/material.dart';
import '../theme/app_theme_tokens.dart';

/// Membaca skala preferensi aplikasi tanpa mengubah tema Material eksternal.
double researchTextScale(BuildContext context) {
  final theme = Theme.of(context);
  return theme.extension<AppThemeTokens>() == null
      ? 1
      : (theme.textTheme.bodyMedium?.fontSize ?? 13) / 13;
}

/// Memilih serif editorial tanpa mengabaikan pilihan font aksesibel pengguna.
TextStyle researchTitleStyle(
  BuildContext context, {
  double size = 20,
  Color? color,
  double height = 1.15,
}) {
  final family = Theme.of(context).textTheme.bodyMedium?.fontFamily;
  return TextStyle(
    fontFamily: family == 'InstrumentSans' || family == null
        ? 'Newsreader'
        : family,
    fontSize: size * researchTextScale(context),
    height: height,
    fontWeight: FontWeight.w500,
    color: color ?? context.appThemeTokens.ink,
  );
}

/// Metadata bagian dengan jarak huruf sesuai acuan dan warna tema aktif.
class ResearchEyebrow extends StatelessWidget {
  /// Menetapkan label bagian dan warna opsional yang kontras.
  const ResearchEyebrow(this.label, {super.key, this.color});
  final String label;
  final Color? color;

  /// Menampilkan label ringkas yang dapat membungkus pada teks besar.
  @override
  Widget build(BuildContext context) => Text(
    label.toUpperCase(),
    style: TextStyle(
      fontFamily: 'JetBrainsMono',
      fontSize: 10.5 * researchTextScale(context),
      height: 1.4,
      letterSpacing: 1.4,
      fontWeight: FontWeight.w500,
      color: color ?? context.appThemeTokens.inkSoft,
    ),
  );
}

/// Permukaan kartu bersama dengan geometri konsisten pada enam tema.
class ResearchCard extends StatelessWidget {
  /// Menampung konten tanpa mengunci tinggi agar aman bagi teks panjang.
  const ResearchCard({
    super.key,
    required this.child,
    this.padding = const EdgeInsets.all(20),
    this.accented = false,
  });
  final Widget child;
  final EdgeInsetsGeometry padding;
  final bool accented;

  /// Menggunakan aksen tema untuk kartu utama dan permukaan untuk kartu biasa.
  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final content = Padding(padding: padding, child: child);
    return Container(
      clipBehavior: accented ? Clip.antiAlias : Clip.none,
      decoration: BoxDecoration(
        color: accented ? tokens.heroBackground : tokens.surface,
        borderRadius: BorderRadius.circular(26),
        border: accented ? null : Border.all(color: tokens.border),
      ),
      child: accented
          ? CustomPaint(
              painter: _HeroRingsPainter(tokens.heroForeground),
              child: content,
            )
          : content,
    );
  }
}

/// Menggambar tiga lingkaran samar pada sudut hero sesuai latar prototype.
class _HeroRingsPainter extends CustomPainter {
  /// Mengikat warna kontras hero tanpa menambah aset atau jaringan.
  const _HeroRingsPainter(this.color);
  final Color color;

  /// Menempatkan motif di luar sudut kanan atas dan mengikuti clipping kartu.
  @override
  void paint(Canvas canvas, Size size) {
    final pen = Paint()
      ..color = color.withValues(alpha: .13)
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1;
    for (final radius in [40.0, 70.0, 100.0]) {
      canvas.drawCircle(Offset(size.width - 40, 20), radius, pen);
    }
  }

  /// Menggambar ulang hanya bila warna kontras hero berubah.
  @override
  bool shouldRepaint(_HeroRingsPainter oldDelegate) =>
      oldDelegate.color != color;
}
