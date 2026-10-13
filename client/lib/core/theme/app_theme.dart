// Purpose: mendefinisikan ColorScheme gelap Slate & Copper tunggal beserta ThemeData.
// Seluruh nilai hex berasal langsung dari CSS var cortex-research-prototype.html; layar mengimpor AppColors/AppTheme dan tidak memakai hex mentah di luar berkas ini.

import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

// Design tokens

abstract final class AppColors {
  // Nilai transparan bersama agar layar tidak memakai Colors mentah.
  static const transparent = Color(0x00000000);

  // Background & surface
  static const background = Color(0xFF14171C);
  static const surface = Color(0xFF1C2027);
  static const surface2 = Color(0xFF232830);

  // Borders
  static const border = Color(0xFF2B3038);
  static const borderSoft = Color(0xFF23272E);

  // Text / ink
  static const ink = Color(0xFFE8E6E1);
  static const inkSoft = Color(0xFF9296A0);
  static const inkFaint = Color(0xFF5C616A);

  // Primary — Copper
  static const copper = Color(0xFFE0A458);
  static const onCopper = Color(0xFF1C1710);
  static const copperTint = Color(0xFF2B2216);

  // Secondary — Steel
  static const steel = Color(0xFF4D7EA8);
  static const onSteel = Color(0xFFF2F6FA);
  static const steelTint = Color(0xFF1E2A34);

  // Success — Sage
  static const sage = Color(0xFF6FA089);
  static const onSage = Color(0xFF12241D);
  static const sageTint = Color(0xFF1B2721);

  // Danger — Terracotta
  static const terracotta = Color(0xFFC1665A);
  static const onTerracotta = Color(0xFFFFFFFF);
  static const terracottaTint = Color(0xFF2A1917);

  // Overlay media dan bayangan untuk chrome pembaca (bukan warna semantik).
  static const overlay = Color(0xFF000000);
  static const onOverlay = Color(0xFFFFFFFF);
  static const overlayBorder = Color(0x1FFFFFFF);
  static const overlayBorderStrong = Color(0x3DFFFFFF);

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

// Typography

abstract final class AppTextStyles {
  // Mono style used for metadata (arXiv ID, dates, timestamps).
  static TextStyle mono({
    double fontSize = 12,
    Color color = AppColors.inkSoft,
    FontWeight fontWeight = FontWeight.w400,
  }) => GoogleFonts.ibmPlexMono(
    fontSize: fontSize,
    color: color,
    fontWeight: fontWeight,
  );

  // Serif style used for paper titles and reader content.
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

// ThemeData

abstract final class AppTheme {
  static ThemeData get dark {
    final base = ThemeData.dark(useMaterial3: true);
    final textTheme = GoogleFonts.ibmPlexSansTextTheme(base.textTheme).copyWith(
      // Serif headings
      headlineLarge: GoogleFonts.sourceSerif4(
        fontSize: 26,
        fontWeight: FontWeight.w600,
        color: AppColors.ink,
        height: 1.28,
      ),
      headlineMedium: GoogleFonts.sourceSerif4(
        fontSize: 22,
        fontWeight: FontWeight.w600,
        color: AppColors.ink,
        height: 1.3,
      ),
      headlineSmall: GoogleFonts.sourceSerif4(
        fontSize: 19,
        fontWeight: FontWeight.w600,
        color: AppColors.ink,
        height: 1.32,
      ),
      titleLarge: GoogleFonts.sourceSerif4(
        fontSize: 16,
        fontWeight: FontWeight.w600,
        color: AppColors.ink,
      ),
      // Sans UI text
      bodyLarge: GoogleFonts.ibmPlexSans(
        fontSize: 14,
        color: AppColors.ink,
        height: 1.5,
      ),
      bodyMedium: GoogleFonts.ibmPlexSans(
        fontSize: 13,
        color: AppColors.inkSoft,
        height: 1.5,
      ),
      bodySmall: GoogleFonts.ibmPlexSans(
        fontSize: 11.5,
        color: AppColors.inkSoft,
      ),
      labelLarge: GoogleFonts.ibmPlexSans(
        fontSize: 13.5,
        fontWeight: FontWeight.w600,
        color: AppColors.ink,
      ),
      labelMedium: GoogleFonts.ibmPlexSans(
        fontSize: 12,
        fontWeight: FontWeight.w500,
        color: AppColors.inkSoft,
      ),
      labelSmall: GoogleFonts.ibmPlexMono(
        fontSize: 10.8,
        letterSpacing: 0.03,
        color: AppColors.inkFaint,
      ),
    );

    const scheme = ColorScheme(
      brightness: Brightness.dark,
      // Copper → primary
      primary: AppColors.copper,
      onPrimary: AppColors.onCopper,
      primaryContainer: AppColors.copperTint,
      onPrimaryContainer: AppColors.copper,
      // Steel → secondary
      secondary: AppColors.steel,
      onSecondary: AppColors.onSteel,
      secondaryContainer: AppColors.steelTint,
      onSecondaryContainer: AppColors.steel,
      // Terracotta → error
      error: AppColors.terracotta,
      onError: AppColors.onTerracotta,
      errorContainer: AppColors.terracottaTint,
      onErrorContainer: AppColors.terracotta,
      // Surfaces
      surface: AppColors.surface,
      onSurface: AppColors.ink,
      surfaceContainerLowest: AppColors.background,
      surfaceContainerLow: AppColors.background,
      surfaceContainer: AppColors.surface2,
      surfaceContainerHigh: AppColors.surface2,
      surfaceContainerHighest: AppColors.surface2,
      onSurfaceVariant: AppColors.inkSoft,
      outline: AppColors.border,
      outlineVariant: AppColors.borderSoft,
      scrim: Color(0x99000000),
      inverseSurface: AppColors.ink,
      onInverseSurface: AppColors.background,
      inversePrimary: AppColors.copperTint,
      shadow: Color(0xFF000000),
      surfaceTint: Colors.transparent,
    );

    return base.copyWith(
      colorScheme: scheme,
      scaffoldBackgroundColor: AppColors.background,
      textTheme: textTheme,
      primaryTextTheme: textTheme,
      // AppBar
      appBarTheme: AppBarTheme(
        backgroundColor: AppColors.surface,
        foregroundColor: AppColors.ink,
        surfaceTintColor: Colors.transparent,
        elevation: 0,
        scrolledUnderElevation: 0,
        centerTitle: false,
        titleTextStyle: GoogleFonts.sourceSerif4(
          fontSize: 20,
          fontWeight: FontWeight.w600,
          color: AppColors.ink,
          letterSpacing: 0.01,
        ),
        iconTheme: const IconThemeData(color: AppColors.inkSoft),
        actionsIconTheme: const IconThemeData(color: AppColors.inkSoft),
        toolbarHeight: 56,
        shadowColor: Colors.transparent,
        shape: const Border(
          bottom: BorderSide(color: AppColors.borderSoft, width: 1),
        ),
      ),
      // Bottom NavigationBar
      navigationBarTheme: NavigationBarThemeData(
        backgroundColor: AppColors.surface,
        surfaceTintColor: Colors.transparent,
        shadowColor: Colors.transparent,
        elevation: 0,
        indicatorColor: AppColors.copperTint,
        indicatorShape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(10),
        ),
        iconTheme: WidgetStateProperty.resolveWith((states) {
          if (states.contains(WidgetState.selected)) {
            return const IconThemeData(color: AppColors.copper, size: 22);
          }
          return const IconThemeData(color: AppColors.inkSoft, size: 22);
        }),
        labelTextStyle: WidgetStateProperty.resolveWith((states) {
          if (states.contains(WidgetState.selected)) {
            return GoogleFonts.ibmPlexSans(
              fontSize: 11,
              fontWeight: FontWeight.w600,
              color: AppColors.copper,
            );
          }
          return GoogleFonts.ibmPlexSans(
            fontSize: 11,
            fontWeight: FontWeight.w500,
            color: AppColors.inkSoft,
          );
        }),
        labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
        overlayColor: WidgetStateProperty.all(Colors.transparent),
      ),
      // NavigationRail
      navigationRailTheme: const NavigationRailThemeData(
        backgroundColor: AppColors.surface,
        selectedIconTheme: IconThemeData(color: AppColors.copper),
        unselectedIconTheme: IconThemeData(color: AppColors.inkSoft),
        indicatorColor: AppColors.copperTint,
        useIndicator: true,
      ),
      // Cards
      cardTheme: const CardThemeData(
        elevation: 0,
        color: AppColors.surface,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.all(Radius.circular(14)),
          side: BorderSide(color: AppColors.border, width: 1),
        ),
        margin: EdgeInsets.only(bottom: 12),
        surfaceTintColor: Colors.transparent,
      ),
      // Filled + Outlined Buttons
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          backgroundColor: AppColors.copper,
          foregroundColor: AppColors.onCopper,
          textStyle: GoogleFonts.ibmPlexSans(
            fontSize: 13.5,
            fontWeight: FontWeight.w600,
          ),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(11),
          ),
          padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 13),
          elevation: 0,
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          foregroundColor: AppColors.ink,
          side: const BorderSide(color: AppColors.border, width: 1.4),
          textStyle: GoogleFonts.ibmPlexSans(
            fontSize: 13.5,
            fontWeight: FontWeight.w600,
          ),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(11),
          ),
          padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 13),
        ),
      ),
      textButtonTheme: TextButtonThemeData(
        style: TextButton.styleFrom(
          foregroundColor: AppColors.copper,
          textStyle: GoogleFonts.ibmPlexSans(
            fontSize: 13,
            fontWeight: FontWeight.w600,
          ),
        ),
      ),
      // Input fields
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: AppColors.surface2,
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(10),
          borderSide: const BorderSide(color: AppColors.border),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(10),
          borderSide: const BorderSide(color: AppColors.border),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(10),
          borderSide: const BorderSide(color: AppColors.copper, width: 1.5),
        ),
        errorBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(10),
          borderSide: const BorderSide(color: AppColors.terracotta),
        ),
        focusedErrorBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(10),
          borderSide: const BorderSide(color: AppColors.terracotta, width: 1.5),
        ),
        contentPadding: const EdgeInsets.symmetric(
          horizontal: 14,
          vertical: 12,
        ),
        hintStyle: GoogleFonts.ibmPlexSans(
          fontSize: 13,
          color: AppColors.inkFaint,
        ),
        labelStyle: GoogleFonts.ibmPlexSans(
          fontSize: 13,
          color: AppColors.inkSoft,
        ),
        floatingLabelStyle: GoogleFonts.ibmPlexSans(
          fontSize: 12,
          color: AppColors.copper,
        ),
      ),
      // Chips
      chipTheme: ChipThemeData(
        backgroundColor: AppColors.surface,
        selectedColor: AppColors.steel,
        labelStyle: GoogleFonts.ibmPlexSans(
          fontSize: 12,
          fontWeight: FontWeight.w500,
          color: AppColors.inkSoft,
        ),
        selectedShadowColor: Colors.transparent,
        shadowColor: Colors.transparent,
        elevation: 0,
        pressElevation: 0,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(20),
          side: const BorderSide(color: AppColors.border, width: 1.4),
        ),
        padding: const EdgeInsets.symmetric(horizontal: 13, vertical: 7),
      ),
      // Divider
      dividerTheme: const DividerThemeData(
        color: AppColors.borderSoft,
        thickness: 1,
        space: 1,
      ),
      // Segmented button
      segmentedButtonTheme: SegmentedButtonThemeData(
        style: ButtonStyle(
          backgroundColor: WidgetStateProperty.resolveWith((states) {
            if (states.contains(WidgetState.selected)) return AppColors.steel;
            return AppColors.surface2;
          }),
          foregroundColor: WidgetStateProperty.resolveWith((states) {
            if (states.contains(WidgetState.selected)) return AppColors.onSteel;
            return AppColors.inkSoft;
          }),
          side: WidgetStateProperty.all(BorderSide.none),
          shape: WidgetStateProperty.all(
            const RoundedRectangleBorder(
              borderRadius: BorderRadius.all(Radius.circular(8)),
            ),
          ),
          textStyle: WidgetStateProperty.all(
            GoogleFonts.ibmPlexSans(
              fontSize: 11.5,
              fontWeight: FontWeight.w600,
            ),
          ),
        ),
      ),
      // SnackBar
      snackBarTheme: SnackBarThemeData(
        backgroundColor: AppColors.surface2,
        contentTextStyle: GoogleFonts.ibmPlexSans(
          fontSize: 13,
          color: AppColors.ink,
        ),
        actionTextColor: AppColors.copper,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
        behavior: SnackBarBehavior.floating,
      ),
      // Progress indicator
      progressIndicatorTheme: const ProgressIndicatorThemeData(
        color: AppColors.copper,
        linearTrackColor: AppColors.surface2,
      ),
      // Switch
      switchTheme: SwitchThemeData(
        thumbColor: WidgetStateProperty.resolveWith((states) {
          if (states.contains(WidgetState.selected)) return AppColors.copper;
          return AppColors.inkSoft;
        }),
        trackColor: WidgetStateProperty.resolveWith((states) {
          if (states.contains(WidgetState.selected)) {
            return AppColors.copperTint;
          }
          return AppColors.surface2;
        }),
        trackOutlineColor: WidgetStateProperty.resolveWith((states) {
          if (states.contains(WidgetState.selected)) return AppColors.copper;
          return AppColors.border;
        }),
      ),
      // Scrollbar
      scrollbarTheme: const ScrollbarThemeData(
        thumbColor: WidgetStatePropertyAll(AppColors.border),
      ),
    );
  }
}

// iOS-style push transition

/// Standard slide-from-right transition matching the prototype's
/// `cubic-bezier(.32,.72,0,1)` easing.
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
