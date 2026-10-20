// Menyediakan warna kompatibel dan pintu masuk tema untuk seluruh layar.
// Seluruh nilai warna terpusat di sini agar layar tidak mendefinisikan warna mentah.

import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

import 'app_appearance.dart';
import 'app_theme_data.dart';

export 'app_appearance.dart';
export 'app_appearance_secure_storage.dart';
export 'app_typography.dart';
export 'app_theme_tokens.dart';

// Token warna lama dan palet mode terang.

/// Menjaga simbol warna lama sambil menyediakan palet mode terang.
abstract final class AppColors {
  // Nilai transparan bersama agar layar tidak memakai Colors mentah.
  static const transparent = Color(0x00000000);

  // Background & surface
  static const background = Color(0xFF14171C);
  static const surface = Color(0xFF1C2027);
  static const surface2 = Color(0xFF232830);

  // Borders
  static const border = Color(0xFF2B3038);
  static const borderStrong = Color(0xFF3A4049);
  static const borderSoft = Color(0xFF23272E);

  // Text / ink
  static const ink = Color(0xFFE8E6E1);
  static const ink2 = Color(0xFFB4B2AB);
  static const inkSoft = Color(0xFF9296A0);
  static const inkFaint = Color(0xFF6B717C);

  // Aksen utama copper.
  static const copper = Color(0xFFE0A458);
  static const onCopper = Color(0xFF1C1710);
  static const copperTint = Color(0xFF2B2216);

  // Aksen sekunder steel.
  static const steel = Color(0xFF4D7EA8);
  static const onSteel = Color(0xFFF2F6FA);
  static const steelTint = Color(0xFF1E2A34);

  // Warna status berhasil sage.
  static const sage = Color(0xFF6FA089);
  static const onSage = Color(0xFF12241D);
  static const sageTint = Color(0xFF1B2721);

  // Warna status berbahaya terracotta.
  static const terracotta = Color(0xFFC1665A);
  static const onTerracotta = Color(0xFFFFFFFF);
  static const terracottaTint = Color(0xFF2A1917);

  // Varian teks aksen pada mode gelap agar tetap kontras di atas latar gelap.
  static const steelText = Color(0xFF8DB4D6);
  static const sageText = Color(0xFF8FBFA8);
  static const terracottaText = Color(0xFFD9857A);

  // Overlay media dan bayangan untuk chrome pembaca (bukan warna semantik).
  static const overlay = Color(0xFF000000);
  static const onOverlay = Color(0xFFFFFFFF);
  static const overlayBorder = Color(0x1FFFFFFF);
  static const overlayBorderStrong = Color(0x3DFFFFFF);

  // Light-mode palette stays beside the legacy palette for centralized color values.
  static const lightBackground = Color(0xFFF6F4EF);
  static const lightSurface = Color(0xFFFFFFFF);
  static const lightSurface2 = Color(0xFFECE8DF);
  static const lightBorder = Color(0xFFDEDAD0);
  static const lightBorderStrong = Color(0xFFC9C3B6);
  static const lightBorderSoft = Color(0xFFE9E5DC);
  static const lightInk = Color(0xFF1B1E24);
  static const lightInk2 = Color(0xFF454A54);
  static const lightInkSoft = Color(0xFF5F646F);
  static const lightInkFaint = Color(0xFF8A8E97);
  static const lightCopper = Color(0xFF8F550A);
  static const lightOnCopper = Color(0xFFFFFFFF);
  static const lightCopperTint = Color(0xFFF4E3CE);
  static const lightSteel = Color(0xFF2D5F8C);
  static const lightOnSteel = Color(0xFFFFFFFF);
  static const lightSteelTint = Color(0xFFDCEAF3);
  static const lightSage = Color(0xFF2B7352);
  static const lightOnSage = Color(0xFFFFFFFF);
  static const lightSageTint = Color(0xFFDFEEE5);
  static const lightTerracotta = Color(0xFFA8473B);
  static const lightOnTerracotta = Color(0xFFFFFFFF);
  static const lightTerracottaTint = Color(0xFFF4E0DC);
  static const scrim = Color(0x99000000);
  static const shadow = Color(0xFF000000);

  // Category palette (categorical only — not for semantic use)
  static const catAI = Color(0xFFE0A458);
  static const catAIText = Color(0xFF1C1710);
  static const catLG = Color(0xFF6FA089);
  static const catLGText = Color(0xFF12241D);
  static const catCL = Color(0xFF4D7EA8);
  static const catCLText = Color(0xFFF2F6FA);
  static const catCV = Color(0xFF5B8C99);
  static const catCVText = Color(0xFFF0F7F8);
  static const catIR = Color(0xFFA9707E);
  static const catIRText = Color(0xFFFBF0F2);
  static const catStatML = Color(0xFF8B7CA6);
  static const catStatMLText = Color(0xFFF5F2FA);

  /// Returns the category background/text pair for a given arXiv category key.
  static (Color bg, Color fg) categoryColors(String category) {
    return switch (category.toLowerCase()) {
      'cs.ai' || 'ai' => (catAI, catAIText),
      'cs.lg' || 'machine-learning' => (catLG, catLGText),
      'cs.cl' || 'nlp' => (catCL, catCLText),
      'cs.cv' || 'computer-vision' => (catCV, catCVText),
      'cs.ir' || 'information-retrieval' => (catIR, catIRText),
      'stat.ml' || 'statistical-ml' => (catStatML, catStatMLText),
      _ => (surface2, inkSoft),
    };
  }
}

// Gaya tipografi konten yang dipakai layar lama.

/// Mempertahankan gaya tipografi kompatibel untuk konten layar lama.
abstract final class AppTextStyles {
  /// Membentuk gaya monospace untuk metadata.
  static TextStyle mono({
    double fontSize = 12,
    Color color = AppColors.inkSoft,
    FontWeight fontWeight = FontWeight.w400,
  }) => GoogleFonts.ibmPlexMono(
    fontSize: fontSize,
    color: color,
    fontWeight: fontWeight,
  );

  /// Membentuk gaya serif untuk judul paper dan isi Reader.
  static TextStyle serif({
    double fontSize = 15,
    Color color = AppColors.ink,
    FontWeight fontWeight = FontWeight.w600,
  }) => GoogleFonts.sourceSerif4(
    fontSize: fontSize,
    color: color,
    fontWeight: fontWeight,
  );
}

// Pintu masuk tema yang dipakai aplikasi dan layar.

/// Menyediakan tema lama dan tema yang mengikuti preferensi aplikasi.
abstract final class AppTheme {
  /// Mengembalikan tema gelap lama agar pemanggil terdahulu tetap berfungsi.
  static ThemeData get dark => AppThemeData.dark;

  /// Mengembalikan tema terang aplikasi.
  static ThemeData get light => AppThemeData.light;

  /// Memilih tema berdasarkan preferensi tampilan yang tersimpan.
  static ThemeData forPreferences(AppAppearancePreferences preferences) =>
      AppThemeData.build(
        preferences.colorTheme,
        preferences.themeMode,
        preferences.fontFamily,
        fontSize: preferences.fontSize,
      );
}

// Transisi rute horizontal.

/// Menggerakkan rute baru dari kanan dengan kurva easing aplikasi.
Route<T> slideRoute<T>(Widget screen, {RouteSettings? settings}) {
  return PageRouteBuilder<T>(
    settings: settings,
    transitionDuration: const Duration(milliseconds: 300),
    reverseTransitionDuration: const Duration(milliseconds: 260),
    pageBuilder: (_, __, ___) => screen,
    transitionsBuilder: (_, animation, __, child) {
      final curved = CurvedAnimation(
        parent: animation,
        curve: const Cubic(0.32, 0.72, 0, 1),
      );
      return SlideTransition(
        position: Tween(
          begin: const Offset(1, 0),
          end: Offset.zero,
        ).animate(curved),
        child: child,
      );
    },
  );
}
