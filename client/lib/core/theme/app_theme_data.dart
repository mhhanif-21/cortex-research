// Membangun ThemeData untuk kedua mode dan font aplikasi.
// Seluruh warna diambil dari token terpusat agar setiap layar memakai palet konsisten.

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'app_appearance.dart';
import 'app_typography.dart';
import 'app_theme_tokens.dart';

/// Menyediakan tema kompatibel dan tema dinamis untuk preferensi aplikasi.
abstract final class AppThemeData {
  /// Mengembalikan tema gelap kompatibel dengan simbol tema sebelumnya.
  static ThemeData get dark =>
      build(AppColorTheme.cortex, AppThemeMode.dark, AppFontFamily.systemSans);

  /// Mengembalikan tema terang aplikasi.
  static ThemeData get light =>
      build(AppColorTheme.cortex, AppThemeMode.light, AppFontFamily.systemSans);

  /// Membangun skema warna, tipografi, dan komponen untuk tema dan preferensi aktif.
  static ThemeData build(
    AppColorTheme colorTheme,
    AppThemeMode mode,
    AppFontFamily fontFamily, {
    AppFontSize fontSize = AppFontSize.medium,
  }) {
    final tokens = AppThemeTokens.forTheme(colorTheme, mode);
    final scale = fontSize.scale;
    final resolvedFontFamily = fontFamily.flutterFamily ?? 'InstrumentSans';
    final base = mode == AppThemeMode.dark
        ? ThemeData.dark(useMaterial3: true)
        : ThemeData.light(useMaterial3: true);
    final textTheme = base.typography.englishLike
        .merge(base.textTheme)
        .copyWith(
          // Heading memakai ukuran dan bobot yang konsisten pada seluruh layar.
          headlineLarge: TextStyle(
            fontFamily: resolvedFontFamily,
            fontSize: 26,
            fontWeight: FontWeight.w600,
            color: tokens.ink,
            height: 1.28,
          ),
          headlineMedium: TextStyle(
            fontFamily: resolvedFontFamily,
            fontSize: 22,
            fontWeight: FontWeight.w600,
            color: tokens.ink,
            height: 1.3,
          ),
          headlineSmall: TextStyle(
            fontFamily: resolvedFontFamily,
            fontSize: 19,
            fontWeight: FontWeight.w600,
            color: tokens.ink,
            height: 1.32,
          ),
          titleLarge: TextStyle(
            fontFamily: resolvedFontFamily,
            fontSize: 16,
            fontWeight: FontWeight.w600,
            color: tokens.ink,
          ),
          // Teks antarmuka memakai kontras yang sesuai dengan palet aktif.
          bodyLarge: TextStyle(
            fontFamily: resolvedFontFamily,
            fontSize: 14,
            color: tokens.ink,
            height: 1.5,
          ),
          bodyMedium: TextStyle(
            fontFamily: resolvedFontFamily,
            fontSize: 13,
            color: tokens.inkSoft,
            height: 1.5,
          ),
          bodySmall: TextStyle(
            fontFamily: resolvedFontFamily,
            fontSize: 11.5,
            color: tokens.inkSoft,
          ),
          labelLarge: TextStyle(
            fontFamily: resolvedFontFamily,
            fontSize: 13.5,
            fontWeight: FontWeight.w600,
            color: tokens.ink,
          ),
          labelMedium: TextStyle(
            fontFamily: resolvedFontFamily,
            fontSize: 12,
            fontWeight: FontWeight.w500,
            color: tokens.inkSoft,
          ),
          labelSmall: TextStyle(
            fontFamily: resolvedFontFamily,
            fontSize: 10.8,
            letterSpacing: 0.03,
            color: tokens.inkFaint,
          ),
        );
    final resolvedTextTheme = AppTypography.applyToTheme(
      textTheme.apply(fontSizeFactor: fontSize.scale),
      fontFamily,
    );

    final scheme = ColorScheme(
      brightness: mode == AppThemeMode.dark
          ? Brightness.dark
          : Brightness.light,
      // Warna copper menjadi aksen utama pada kedua mode.
      primary: tokens.copper,
      onPrimary: tokens.onCopper,
      primaryContainer: tokens.copperTint,
      onPrimaryContainer: tokens.copper,
      // Warna steel menjadi aksen sekunder pada kedua mode.
      secondary: tokens.steel,
      onSecondary: tokens.onSteel,
      secondaryContainer: tokens.steelTint,
      onSecondaryContainer: tokens.steel,
      // Warna terracotta menandai status kesalahan.
      error: tokens.terracotta,
      onError: tokens.onTerracotta,
      errorContainer: tokens.terracottaTint,
      onErrorContainer: tokens.terracotta,
      // Permukaan dan garis tepi mengikuti mode yang dipilih.
      surface: tokens.surface,
      onSurface: tokens.ink,
      surfaceContainerLowest: tokens.background,
      surfaceContainerLow: tokens.background,
      surfaceContainer: tokens.surface2,
      surfaceContainerHigh: tokens.surface2,
      surfaceContainerHighest: tokens.surface2,
      onSurfaceVariant: tokens.ink2,
      outline: tokens.border,
      outlineVariant: tokens.borderStrong,
      scrim: tokens.scrim,
      inverseSurface: tokens.ink,
      onInverseSurface: tokens.background,
      inversePrimary: tokens.copperTint,
      shadow: tokens.overlay,
      surfaceTint: tokens.transparent,
    );

    return base.copyWith(
      extensions: <ThemeExtension<dynamic>>[tokens],
      colorScheme: scheme,
      scaffoldBackgroundColor: tokens.background,
      textTheme: resolvedTextTheme,
      primaryTextTheme: resolvedTextTheme,
      // App bar memakai warna chrome dari token aktif.
      appBarTheme: AppBarTheme(
        systemOverlayStyle: SystemUiOverlayStyle(
          statusBarColor: tokens.background,
          systemNavigationBarColor: tokens.background,
          statusBarIconBrightness: mode == AppThemeMode.dark
              ? Brightness.light
              : Brightness.dark,
          systemNavigationBarIconBrightness: mode == AppThemeMode.dark
              ? Brightness.light
              : Brightness.dark,
        ),
        backgroundColor: tokens.surface,
        foregroundColor: tokens.ink,
        surfaceTintColor: tokens.transparent,
        elevation: 0,
        scrolledUnderElevation: 0,
        centerTitle: false,
        titleTextStyle: TextStyle(
          fontFamily: resolvedFontFamily,
          fontSize: 20 * scale,
          fontWeight: FontWeight.w600,
          color: tokens.ink,
          letterSpacing: 0.01,
        ),
        iconTheme: IconThemeData(color: tokens.inkSoft),
        actionsIconTheme: IconThemeData(color: tokens.inkSoft),
        toolbarHeight: 56,
        shadowColor: tokens.transparent,
        shape: Border(bottom: BorderSide(color: tokens.borderSoft, width: 1)),
      ),
      // Navigasi bawah membedakan tujuan aktif dan nonaktif.
      navigationBarTheme: NavigationBarThemeData(
        backgroundColor: tokens.surface,
        surfaceTintColor: tokens.transparent,
        shadowColor: tokens.transparent,
        elevation: 0,
        indicatorColor: tokens.copperTint,
        indicatorShape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(10),
        ),
        iconTheme: WidgetStateProperty.resolveWith((states) {
          if (states.contains(WidgetState.selected)) {
            return IconThemeData(color: tokens.copper, size: 22);
          }
          return IconThemeData(color: tokens.inkSoft, size: 22);
        }),
        labelTextStyle: WidgetStateProperty.resolveWith((states) {
          if (states.contains(WidgetState.selected)) {
            return TextStyle(
              fontFamily: resolvedFontFamily,
              fontSize: 11 * scale,
              fontWeight: FontWeight.w600,
              color: tokens.copper,
            );
          }
          return TextStyle(
            fontFamily: resolvedFontFamily,
            fontSize: 11 * scale,
            fontWeight: FontWeight.w500,
            color: tokens.inkSoft,
          );
        }),
        labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
        overlayColor: WidgetStateProperty.all(tokens.transparent),
      ),
      // Rail navigasi mengikuti palet yang sama dengan navigasi bawah.
      navigationRailTheme: NavigationRailThemeData(
        backgroundColor: tokens.surface,
        selectedIconTheme: IconThemeData(color: tokens.copper),
        unselectedIconTheme: IconThemeData(color: tokens.inkSoft),
        indicatorColor: tokens.copperTint,
        useIndicator: true,
      ),
      // Kartu memakai batas halus agar terpisah dari latar.
      cardTheme: CardThemeData(
        elevation: 0,
        color: tokens.surface,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.all(Radius.circular(14)),
          side: BorderSide(color: tokens.border, width: 1),
        ),
        margin: EdgeInsets.only(bottom: 12),
        surfaceTintColor: tokens.transparent,
      ),
      // Tombol utama dan sekunder menggunakan aksen tema aktif.
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          backgroundColor: tokens.copper,
          foregroundColor: tokens.onCopper,
          textStyle: TextStyle(
            fontFamily: resolvedFontFamily,
            fontSize: 13.5 * scale,
            fontWeight: FontWeight.w600,
          ),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(16),
          ),
          padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 13),
          elevation: 0,
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          foregroundColor: tokens.ink,
          side: BorderSide(color: tokens.border, width: 1.4),
          textStyle: TextStyle(
            fontFamily: resolvedFontFamily,
            fontSize: 13.5 * scale,
            fontWeight: FontWeight.w600,
          ),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(16),
          ),
          padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 13),
        ),
      ),
      textButtonTheme: TextButtonThemeData(
        style: TextButton.styleFrom(
          foregroundColor: tokens.copper,
          textStyle: TextStyle(
            fontFamily: resolvedFontFamily,
            fontSize: 13 * scale,
            fontWeight: FontWeight.w600,
          ),
        ),
      ),
      // Kolom input menampilkan batas fokus dan kesalahan dengan jelas.
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: tokens.surface2,
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(10),
          borderSide: BorderSide(color: tokens.border),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(10),
          borderSide: BorderSide(color: tokens.border),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(10),
          borderSide: BorderSide(color: tokens.copper, width: 1.5),
        ),
        errorBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(10),
          borderSide: BorderSide(color: tokens.terracotta),
        ),
        focusedErrorBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(10),
          borderSide: BorderSide(color: tokens.terracotta, width: 1.5),
        ),
        contentPadding: const EdgeInsets.symmetric(
          horizontal: 14,
          vertical: 12,
        ),
        hintStyle: TextStyle(
          fontFamily: resolvedFontFamily,
          fontSize: 13 * scale,
          color: tokens.inkFaint,
        ),
        labelStyle: TextStyle(
          fontFamily: resolvedFontFamily,
          fontSize: 13 * scale,
          color: tokens.inkSoft,
        ),
        floatingLabelStyle: TextStyle(
          fontFamily: resolvedFontFamily,
          fontSize: 12 * scale,
          color: tokens.copper,
        ),
      ),
      // Chip kategori dan filter mengikuti warna sekunder.
      chipTheme: ChipThemeData(
        backgroundColor: tokens.surface,
        selectedColor: tokens.steel,
        labelStyle: TextStyle(
          fontFamily: resolvedFontFamily,
          fontSize: 12 * scale,
          fontWeight: FontWeight.w500,
          color: tokens.inkSoft,
        ),
        selectedShadowColor: tokens.transparent,
        shadowColor: tokens.transparent,
        elevation: 0,
        pressElevation: 0,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(20),
          side: BorderSide(color: tokens.border, width: 1.4),
        ),
        padding: const EdgeInsets.symmetric(horizontal: 13, vertical: 7),
      ),
      // Pemisah memakai garis tipis dengan kontras rendah.
      dividerTheme: DividerThemeData(
        color: tokens.borderSoft,
        thickness: 1,
        space: 1,
      ),
      // Tombol segmentasi menandai pilihan aktif dengan warna sekunder.
      segmentedButtonTheme: SegmentedButtonThemeData(
        style: ButtonStyle(
          backgroundColor: WidgetStateProperty.resolveWith((states) {
            if (states.contains(WidgetState.selected)) return tokens.steel;
            return tokens.surface2;
          }),
          foregroundColor: WidgetStateProperty.resolveWith((states) {
            if (states.contains(WidgetState.selected)) return tokens.onSteel;
            return tokens.inkSoft;
          }),
          side: WidgetStateProperty.all(BorderSide.none),
          shape: WidgetStateProperty.all(
            const RoundedRectangleBorder(
              borderRadius: BorderRadius.all(Radius.circular(8)),
            ),
          ),
          textStyle: WidgetStateProperty.all(
            TextStyle(
              fontFamily: resolvedFontFamily,
              fontSize: 11.5 * scale,
              fontWeight: FontWeight.w600,
            ),
          ),
        ),
      ),
      // Snack bar mempertahankan kontras pada permukaan mengambang.
      snackBarTheme: SnackBarThemeData(
        backgroundColor: tokens.surface2,
        contentTextStyle: TextStyle(
          fontFamily: resolvedFontFamily,
          fontSize: 13 * scale,
          color: tokens.ink,
        ),
        actionTextColor: tokens.copper,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
        behavior: SnackBarBehavior.floating,
      ),
      // Indikator proses memakai aksen utama.
      progressIndicatorTheme: ProgressIndicatorThemeData(
        color: tokens.copper,
        linearTrackColor: tokens.surface2,
      ),
      // Switch menyampaikan status pilihan melalui track dan thumb.
      switchTheme: SwitchThemeData(
        thumbColor: WidgetStateProperty.resolveWith((states) {
          if (states.contains(WidgetState.selected)) return tokens.copper;
          return tokens.inkSoft;
        }),
        trackColor: WidgetStateProperty.resolveWith((states) {
          if (states.contains(WidgetState.selected)) {
            return tokens.copperTint;
          }
          return tokens.surface2;
        }),
        trackOutlineColor: WidgetStateProperty.resolveWith((states) {
          if (states.contains(WidgetState.selected)) return tokens.copper;
          return tokens.border;
        }),
      ),
      // Scrollbar memakai warna batas agar tetap terlihat pada permukaan.
      scrollbarTheme: ScrollbarThemeData(
        thumbColor: WidgetStatePropertyAll<Color>(tokens.border),
      ),
    );
  }
}
