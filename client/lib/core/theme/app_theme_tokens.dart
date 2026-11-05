// Menerbitkan token warna semantik untuk layar pada kedua mode aplikasi.
// Token tersedia melalui Theme.of(context).extension<AppThemeTokens>().

import 'package:flutter/material.dart';

import 'app_appearance.dart';
import 'app_theme_palettes.dart';

/// Menyediakan warna semantik yang berubah bersama tema dan mode aplikasi.
@immutable
class AppThemeTokens extends ThemeExtension<AppThemeTokens> {
  /// Membuat kumpulan warna semantik untuk satu palet.
  const AppThemeTokens({
    required this.transparent,
    required this.background,
    required this.surface,
    required this.surface2,
    required this.border,
    required this.borderStrong,
    required this.borderSoft,
    required this.ink,
    required this.ink2,
    required this.inkSoft,
    required this.inkFaint,
    required this.copper,
    this.heroBackground = const Color(0xFF23287F),
    this.heroForeground = const Color(0xFFFFFFFF),
    required this.onCopper,
    required this.copperTint,
    required this.steel,
    required this.onSteel,
    required this.steelTint,
    required this.steelText,
    required this.sage,
    required this.onSage,
    required this.sageTint,
    required this.sageText,
    required this.terracotta,
    required this.onTerracotta,
    required this.terracottaTint,
    required this.terracottaText,
    required this.overlay,
    required this.onOverlay,
    required this.overlayBorder,
    required this.overlayBorderStrong,
    required this.catAI,
    required this.catAIText,
    required this.catLG,
    required this.catLGText,
    required this.catCL,
    required this.catCLText,
    required this.catCV,
    required this.catCVText,
    required this.catIR,
    required this.catIRText,
    required this.catStatML,
    required this.catStatMLText,
    required this.scrim,
  });

  final Color transparent;
  final Color background;
  final Color surface;
  final Color surface2;
  final Color border;
  final Color borderStrong;
  final Color borderSoft;
  final Color ink;
  final Color ink2;
  final Color inkSoft;
  final Color inkFaint;
  final Color copper;
  final Color heroBackground;
  final Color heroForeground;
  final Color onCopper;
  final Color copperTint;
  final Color steel;
  final Color onSteel;
  final Color steelTint;
  final Color steelText;
  final Color sage;
  final Color onSage;
  final Color sageTint;
  final Color sageText;
  final Color terracotta;
  final Color onTerracotta;
  final Color terracottaTint;
  final Color terracottaText;
  final Color overlay;
  final Color onOverlay;
  final Color overlayBorder;
  final Color overlayBorderStrong;
  final Color catAI;
  final Color catAIText;
  final Color catLG;
  final Color catLGText;
  final Color catCL;
  final Color catCLText;
  final Color catCV;
  final Color catCVText;
  final Color catIR;
  final Color catIRText;
  final Color catStatML;
  final Color catStatMLText;
  final Color scrim;

  /// Membentuk token untuk keluarga tema dan mode tampilan yang diminta.
  static AppThemeTokens forTheme(AppColorTheme theme, AppThemeMode mode) =>
      AppThemePalettes.resolve(theme, mode);

  /// Membentuk token tema Cortex untuk pemanggil yang belum memilih tema.
  static AppThemeTokens forMode(AppThemeMode mode) =>
      AppThemePalettes.resolve(AppColorTheme.cortex, mode);

  /// Mengubah token utama tanpa mengganti token semantik lainnya.
  @override
  AppThemeTokens copyWith({Color? background, Color? surface, Color? ink}) =>
      AppThemeTokens(
        transparent: transparent,
        background: background ?? this.background,
        surface: surface ?? this.surface,
        surface2: surface2,
        border: border,
        borderStrong: borderStrong,
        borderSoft: borderSoft,
        ink: ink ?? this.ink,
        ink2: ink2,
        inkSoft: inkSoft,
        inkFaint: inkFaint,
        copper: copper,
        heroBackground: heroBackground,
        heroForeground: heroForeground,
        onCopper: onCopper,
        copperTint: copperTint,
        steel: steel,
        onSteel: onSteel,
        steelTint: steelTint,
        steelText: steelText,
        sage: sage,
        onSage: onSage,
        sageTint: sageTint,
        sageText: sageText,
        terracotta: terracotta,
        onTerracotta: onTerracotta,
        terracottaTint: terracottaTint,
        terracottaText: terracottaText,
        overlay: overlay,
        onOverlay: onOverlay,
        overlayBorder: overlayBorder,
        overlayBorderStrong: overlayBorderStrong,
        catAI: catAI,
        catAIText: catAIText,
        catLG: catLG,
        catLGText: catLGText,
        catCL: catCL,
        catCLText: catCLText,
        catCV: catCV,
        catCVText: catCVText,
        catIR: catIR,
        catIRText: catIRText,
        catStatML: catStatML,
        catStatMLText: catStatMLText,
        scrim: scrim,
      );

  /// Menginterpolasi token agar perubahan mode dapat dianimasikan.
  @override
  AppThemeTokens lerp(ThemeExtension<AppThemeTokens>? other, double t) {
    if (other is! AppThemeTokens) return this;
    Color mix(Color first, Color second) => Color.lerp(first, second, t)!;
    return AppThemeTokens(
      transparent: mix(transparent, other.transparent),
      background: mix(background, other.background),
      surface: mix(surface, other.surface),
      surface2: mix(surface2, other.surface2),
      border: mix(border, other.border),
      borderStrong: mix(borderStrong, other.borderStrong),
      borderSoft: mix(borderSoft, other.borderSoft),
      ink: mix(ink, other.ink),
      ink2: mix(ink2, other.ink2),
      inkSoft: mix(inkSoft, other.inkSoft),
      inkFaint: mix(inkFaint, other.inkFaint),
      copper: mix(copper, other.copper),
      heroBackground: mix(heroBackground, other.heroBackground),
      heroForeground: mix(heroForeground, other.heroForeground),
      onCopper: mix(onCopper, other.onCopper),
      copperTint: mix(copperTint, other.copperTint),
      steel: mix(steel, other.steel),
      onSteel: mix(onSteel, other.onSteel),
      steelTint: mix(steelTint, other.steelTint),
      steelText: mix(steelText, other.steelText),
      sage: mix(sage, other.sage),
      onSage: mix(onSage, other.onSage),
      sageTint: mix(sageTint, other.sageTint),
      sageText: mix(sageText, other.sageText),
      terracotta: mix(terracotta, other.terracotta),
      onTerracotta: mix(onTerracotta, other.onTerracotta),
      terracottaTint: mix(terracottaTint, other.terracottaTint),
      terracottaText: mix(terracottaText, other.terracottaText),
      overlay: mix(overlay, other.overlay),
      onOverlay: mix(onOverlay, other.onOverlay),
      overlayBorder: mix(overlayBorder, other.overlayBorder),
      overlayBorderStrong: mix(overlayBorderStrong, other.overlayBorderStrong),
      catAI: mix(catAI, other.catAI),
      catAIText: mix(catAIText, other.catAIText),
      catLG: mix(catLG, other.catLG),
      catLGText: mix(catLGText, other.catLGText),
      catCL: mix(catCL, other.catCL),
      catCLText: mix(catCLText, other.catCLText),
      catCV: mix(catCV, other.catCV),
      catCVText: mix(catCVText, other.catCVText),
      catIR: mix(catIR, other.catIR),
      catIRText: mix(catIRText, other.catIRText),
      catStatML: mix(catStatML, other.catStatML),
      catStatMLText: mix(catStatMLText, other.catStatMLText),
      scrim: mix(scrim, other.scrim),
    );
  }
}

/// Mengambil token tema aktif dengan fallback tema Cortex sesuai kecerahan.
extension AppThemeContextTokens on BuildContext {
  AppThemeTokens get appThemeTokens {
    final theme = Theme.of(this);
    return theme.extension<AppThemeTokens>() ??
        AppThemeTokens.forMode(
          theme.brightness == Brightness.light
              ? AppThemeMode.light
              : AppThemeMode.dark,
        );
  }
}
