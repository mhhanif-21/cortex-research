// Purpose: mendefinisikan seam preferensi dan persistensi pembaca bersama untuk T09.
// MVP ini memakai repositori fake deterministik; penyimpanan lokal terenkripsi dan sinkronisasi jarak jauh di luar baseline klien S6.

import 'package:flutter/material.dart';

import 'reader_models.dart';

class ReaderPreferences {
  const ReaderPreferences({
    this.theme = ReaderTheme.light,
    this.fontScale = 1.0,
    this.fontFamily = 'System',
    this.lineHeight = ReaderLineHeight.comfortable,
    this.contentWidth = ReaderContentWidth.standard,
  });

  final ReaderTheme theme;
  final double fontScale;
  final String fontFamily;
  final ReaderLineHeight lineHeight;
  final ReaderContentWidth contentWidth;

  ReaderPreferences copyWith({
    ReaderTheme? theme,
    double? fontScale,
    String? fontFamily,
    ReaderLineHeight? lineHeight,
    ReaderContentWidth? contentWidth,
  }) {
    return ReaderPreferences(
      theme: theme ?? this.theme,
      fontScale: ReaderPreferences.clampFontScale(fontScale ?? this.fontScale),
      fontFamily: fontFamily ?? this.fontFamily,
      lineHeight: lineHeight ?? this.lineHeight,
      contentWidth: contentWidth ?? this.contentWidth,
    );
  }

  static double clampFontScale(double value) {
    return value.clamp(0.85, 2.0).toDouble();
  }

  /// Menormalkan tema baca: alias lama Malam menjadi Dark, sisanya tetap.
  static ReaderTheme normalizeTheme(ReaderTheme theme) => switch (theme) {
    ReaderTheme.malam => ReaderTheme.dark,
    _ => theme,
  };
}

abstract interface class ReaderPreferencesRepository {
  Future<ReaderPreferences> load();

  Future<ReaderPreferences> save(ReaderPreferences preferences);
}

class ReaderPreferencesStore extends ChangeNotifier {
  ReaderPreferencesStore({
    required this.repository,
    ReaderPreferences initial = const ReaderPreferences(),
  }) : _preferences = _normalize(initial);

  final ReaderPreferencesRepository repository;
  ReaderPreferences _preferences;
  String? _syncError;
  bool _disposed = false;

  /// Menolak notifikasi dari penyimpanan akun lama setelah scope dibuang.
  @override
  void notifyListeners() {
    if (!_disposed) super.notifyListeners();
  }

  /// Mengakhiri scope preferensi tanpa menunggu permintaan lama.
  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }

  ReaderPreferences get preferences => _preferences;
  String? get syncError => _syncError;

  static ReaderPreferences _normalize(ReaderPreferences preferences) =>
      preferences.copyWith(
        theme: ReaderPreferences.normalizeTheme(preferences.theme),
      );

  Future<void> restore() async {
    try {
      _preferences = _normalize(await repository.load());
      _syncError = null;
    } on Object {
      _syncError = 'Preferensi reader belum dapat dimuat dari Core.';
    }
    notifyListeners();
  }

  Future<void> setTheme(ReaderTheme theme) async {
    _preferences = _preferences.copyWith(
      theme: ReaderPreferences.normalizeTheme(theme),
    );
    notifyListeners();
    await _persist();
  }

  Future<void> setFontScale(double scale) async {
    _preferences = _preferences.copyWith(fontScale: scale);
    notifyListeners();
    await _persist();
  }

  Future<void> setFontFamily(String family) async {
    if (!const <String>{'System', 'Serif', 'Sans Serif'}.contains(family)) {
      return;
    }
    _preferences = _preferences.copyWith(fontFamily: family);
    notifyListeners();
    await _persist();
  }

  Future<void> setLineHeight(ReaderLineHeight lineHeight) async {
    _preferences = _preferences.copyWith(lineHeight: lineHeight);
    notifyListeners();
    await _persist();
  }

  Future<void> setContentWidth(ReaderContentWidth contentWidth) async {
    _preferences = _preferences.copyWith(contentWidth: contentWidth);
    notifyListeners();
    await _persist();
  }

  /// Mengembalikan seluruh preferensi reader ke nilai bawaan lalu menyimpan.
  Future<void> reset() async {
    _preferences = const ReaderPreferences();
    notifyListeners();
    await _persist();
  }

  Future<void> _persist() async {
    try {
      _preferences = _normalize(await repository.save(_preferences));
      _syncError = null;
    } on Object {
      // Reader controls remain usable, but production never claims that a
      // failed write was durable. The next restore rehydrates Core's value.
      _syncError = 'Preferensi reader belum tersimpan ke Core.';
    }
    notifyListeners();
  }
}

class ReaderThemeTokens {
  const ReaderThemeTokens({
    required this.background,
    required this.surface,
    required this.text,
    required this.primary,
    Color? textSoft,
    Color? border,
    Color? accent,
  }) : textSoft = textSoft ?? text,
       border = border ?? surface,
       accent = accent ?? primary;

  final Color background;
  final Color surface;
  final Color text;
  final Color primary;
  final Color textSoft;
  final Color border;
  final Color accent;

  static ReaderThemeTokens forTheme(ReaderTheme theme) {
    switch (theme) {
      case ReaderTheme.light:
        return const ReaderThemeTokens(
          background: Color(0xFFF7F3E9),
          surface: Color(0xFFFBF8F0),
          text: Color(0xFF241F16),
          primary: Color(0xFF241F16),
          textSoft: Color(0xFF6B6152),
          border: Color(0xFFE3DAC5),
          accent: Color(0xFFB9803C),
        );
      case ReaderTheme.sepia:
        return const ReaderThemeTokens(
          background: Color(0xFFEDE0C8),
          surface: Color(0xFFF4EAD3),
          text: Color(0xFF3B2E1E),
          primary: Color(0xFF3B2E1E),
          textSoft: Color(0xFF7A6A4E),
          border: Color(0xFFDBCBA8),
          accent: Color(0xFF9C6B2E),
        );
      case ReaderTheme.dark:
        return const ReaderThemeTokens(
          background: Color(0xFF17191C),
          surface: Color(0xFF1F2226),
          text: Color(0xFFDCD8CC),
          primary: Color(0xFFDCD8CC),
          textSoft: Color(0xFF8E8B80),
          border: Color(0xFF2C2F33),
          accent: Color(0xFFE0A458),
        );
      case ReaderTheme.malam:
        return const ReaderThemeTokens(
          background: Color(0xFF000000),
          surface: Color(0xFF0B0B0C),
          text: Color(0xFFC9C6BC),
          primary: Color(0xFFC9C6BC),
          textSoft: Color(0xFF726F67),
          border: Color(0xFF1C1C1D),
          accent: Color(0xFFD79A50),
        );
    }
  }

  ThemeData apply() {
    final base = ThemeData(useMaterial3: true);
    final scheme = base.colorScheme.copyWith(
      primary: primary,
      surface: surface,
      onSurface: text,
      onPrimary: surface,
      outline: border,
    );
    return base.copyWith(
      colorScheme: scheme,
      scaffoldBackgroundColor: background,
      cardColor: surface,
      dividerColor: border,
      textTheme: base.textTheme.apply(bodyColor: text, displayColor: text),
    );
  }
}
