// Purpose: define the shared reader preference and persistence seam for T09.
// Boundary: this MVP uses a deterministic fake repository; encrypted local
// storage and remote synchronization remain outside the S6 client baseline.

import 'package:flutter/material.dart';

import 'reader_models.dart';

class ReaderPreferences {
  const ReaderPreferences({
    this.theme = ReaderTheme.light,
    this.fontScale = 1.0,
  });

  final ReaderTheme theme;
  final double fontScale;

  ReaderPreferences copyWith({ReaderTheme? theme, double? fontScale}) {
    return ReaderPreferences(
      theme: theme ?? this.theme,
      fontScale: ReaderPreferences.clampFontScale(fontScale ?? this.fontScale),
    );
  }

  static double clampFontScale(double value) {
    return value.clamp(1.0, 2.0).toDouble();
  }
}

abstract interface class ReaderPreferencesRepository {
  Future<ReaderPreferences> load();

  Future<ReaderPreferences> save(ReaderPreferences preferences);
}

class FakeReaderPreferencesRepository implements ReaderPreferencesRepository {
  FakeReaderPreferencesRepository({ReaderPreferences? saved})
    : saved = saved ?? const ReaderPreferences();

  ReaderPreferences saved;

  @override
  Future<ReaderPreferences> load() async => saved;

  @override
  Future<ReaderPreferences> save(ReaderPreferences preferences) async {
    saved = preferences;
    return saved;
  }
}

class ReaderPreferencesStore extends ChangeNotifier {
  ReaderPreferencesStore({
    required this.repository,
    ReaderPreferences initial = const ReaderPreferences(),
  }) : _preferences = initial;

  final ReaderPreferencesRepository repository;
  ReaderPreferences _preferences;
  String? _syncError;

  ReaderPreferences get preferences => _preferences;
  String? get syncError => _syncError;

  Future<void> restore() async {
    try {
      _preferences = await repository.load();
      _syncError = null;
    } on Object {
      _syncError = 'Preferensi reader belum dapat dimuat dari Core.';
    }
    notifyListeners();
  }

  Future<void> setTheme(ReaderTheme theme) async {
    _preferences = _preferences.copyWith(theme: theme);
    notifyListeners();
    await _persist();
  }

  Future<void> setFontScale(double scale) async {
    _preferences = _preferences.copyWith(fontScale: scale);
    notifyListeners();
    await _persist();
  }

  Future<void> _persist() async {
    try {
      _preferences = await repository.save(_preferences);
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
  })  : textSoft = textSoft ?? text,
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
          background: Color(0xFFEDF4F2),
          surface: Color(0xFFFFFFFF),
          text: Color(0xFF31473A),
          primary: Color(0xFF31473A),
          textSoft: Color(0xFF5A6F62),
          border: Color(0xFFD4E0D9),
          accent: Color(0xFFB9803C),
        );
      case ReaderTheme.dark:
        return const ReaderThemeTokens(
          background: Color(0xFF17231D),
          surface: Color(0xFF22352A),
          text: Color(0xFFF1F6F2),
          primary: Color(0xFFB7D0BC),
          textSoft: Color(0xFF8BA693),
          border: Color(0xFF2E4537),
          accent: Color(0xFFE0A458),
        );
      case ReaderTheme.sepia:
        return const ReaderThemeTokens(
          background: Color(0xFFF7F1E6),
          surface: Color(0xFFFFF9EF),
          text: Color(0xFF352A22),
          primary: Color(0xFF31473A),
          textSoft: Color(0xFF7A6B5D),
          border: Color(0xFFE2D6C3),
          accent: Color(0xFFB9803C),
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
