// Memverifikasi perubahan preferensi pada binding MaterialApp tanpa mengubah Reader.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/app.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/core/theme/app_appearance.dart';

/// Menjalankan skenario binding appearance yang disuntikkan pada aplikasi.
void main() {
  testWidgets('app rebuilds theme after persisted appearance changes', (
    tester,
  ) async {
    final repository = _TestAppearanceRepository();
    final store = AppAppearanceStore(
      repository: repository,
      accountId: 'binding-account',
    );
    await tester.pumpWidget(
      CortexResearchApp(
        session: const SessionState(isActive: false),
        initialPath: AppRoutes.login,
        appearanceStore: store,
      ),
    );
    await tester.pumpAndSettle();
    expect(
      tester.widget<MaterialApp>(find.byType(MaterialApp)).themeMode,
      ThemeMode.dark,
    );
    await store.setThemeMode(AppThemeMode.light);
    await tester.pumpAndSettle();
    expect(
      tester.widget<MaterialApp>(find.byType(MaterialApp)).themeMode,
      ThemeMode.light,
    );
    await store.setFontFamily(AppFontFamily.systemSerif);
    await tester.pumpAndSettle();
    expect(repository.preferences.fontFamily, AppFontFamily.systemSerif);
    await store.setColorTheme(AppColorTheme.parchment);
    await tester.pumpAndSettle();
    expect(repository.preferences.colorTheme, AppColorTheme.parchment);
    await tester.pumpWidget(const SizedBox.shrink());
    await store.setThemeMode(AppThemeMode.dark);
    store.dispose();
  });
}

/// Menyediakan repository sementara yang hanya digunakan pengujian binding.
class _TestAppearanceRepository implements AppAppearanceRepository {
  AppAppearancePreferences preferences = const AppAppearancePreferences();

  /// Mengembalikan preferensi terakhir untuk controller uji.
  @override
  Future<AppAppearancePreferences> load(String accountId) async => preferences;

  /// Mencatat keberhasilan penyimpanan untuk pemeriksaan binding.
  @override
  Future<void> save(String accountId, AppAppearancePreferences value) async {
    preferences = value;
  }
}
