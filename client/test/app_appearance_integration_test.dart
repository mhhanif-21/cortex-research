// Memverifikasi appearance global pada tab utama dan setelah pemulihan akun.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/core/theme/app_appearance_scope.dart';
import 'package:cortex_research_client/core/theme/app_theme.dart';
import 'package:cortex_research_client/core/widgets/primary_navigation_shell.dart';

/// Menjalankan pemeriksaan tampilan global pada seluruh tab utama.
void main() {
  testWidgets('theme and typography persist across root tabs and restart', (
    tester,
  ) async {
    final repository = _MemoryAppearanceRepository();
    final firstStore = AppAppearanceStore(
      repository: repository,
      accountId: 'appearance-integration',
    );
    await tester.pumpWidget(_buildRootApp(firstStore));
    await tester.pumpAndSettle();

    await firstStore.setThemeMode(AppThemeMode.light);
    await firstStore.setFontFamily(AppFontFamily.systemSerif);
    await firstStore.setFontSize(AppFontSize.large);
    await tester.pumpAndSettle();
    await _expectRootTabTypography(tester);

    await tester.pumpWidget(const SizedBox.shrink());
    firstStore.dispose();
    final restartedStore = AppAppearanceStore(
      repository: repository,
      accountId: 'appearance-integration',
    );
    await restartedStore.restore();
    await tester.pumpWidget(_buildRootApp(restartedStore));
    await tester.pumpAndSettle();
    await _expectRootTabTypography(tester);

    await tester.pumpWidget(const SizedBox.shrink());
    restartedStore.dispose();
  });
}

/// Membentuk shell utama dengan tema yang mengikuti controller appearance.
Widget _buildRootApp(AppAppearanceStore store) => AnimatedBuilder(
  animation: store,
  builder: (context, child) {
    final preferences = store.preferences;
    return MaterialApp(
      theme: AppTheme.forPreferences(
        preferences.copyWith(themeMode: AppThemeMode.light),
      ),
      darkTheme: AppTheme.forPreferences(
        preferences.copyWith(themeMode: AppThemeMode.dark),
      ),
      themeMode: preferences.themeMode == AppThemeMode.light
          ? ThemeMode.light
          : ThemeMode.dark,
      home: AppAppearanceScope(
        store: store,
        child: PrimaryNavigationShell(
          currentPath: AppRoutes.today,
          onNotificationsRequested: () {},
          tabs: const <Widget>[
            _AppearanceRootTab(title: 'Today'),
            _AppearanceRootTab(title: 'Activity'),
            _AppearanceRootTab(title: 'Library'),
            _AppearanceRootTab(title: 'Settings'),
          ],
        ),
      ),
    );
  },
);

/// Memastikan tipografi tema tampil pada setiap tujuan utama.
Future<void> _expectRootTabTypography(WidgetTester tester) async {
  const tabs = <(String, String)>[
    ('primary-tab-today', 'Today'),
    ('primary-tab-pending', 'Activity'),
    ('primary-tab-library', 'Library content'),
    ('primary-tab-settings', 'Settings content'),
  ];
  for (final (tabKey, title) in tabs) {
    await tester.tap(find.byKey(ValueKey(tabKey)));
    await tester.pumpAndSettle();
    final labelFinder = find.descendant(
      of: find.byType(_AppearanceRootTab),
      matching: find.text(title),
    );
    final label = tester.widget<Text>(labelFinder);
    expect(Theme.of(tester.element(labelFinder)).brightness, Brightness.light);
    expect(label.style?.fontFamily, 'serif');
    expect(label.style?.fontSize, greaterThan(14));
  }
}

/// Menyediakan satu halaman dengan gaya teks dari tema aktif.
class _AppearanceRootTab extends StatelessWidget {
  const _AppearanceRootTab({required this.title});

  final String title;

  @override
  Widget build(BuildContext context) => Scaffold(
    body: Center(
      child: Text(
        title == 'Library' || title == 'Settings' ? '$title content' : title,
        style: Theme.of(context).textTheme.bodyLarge,
      ),
    ),
  );
}

/// Menyimpan preferensi untuk mensimulasikan pemulihan setelah aplikasi dibuka ulang.
class _MemoryAppearanceRepository implements AppAppearanceRepository {
  final Map<String, AppAppearancePreferences> _values =
      <String, AppAppearancePreferences>{};

  /// Membaca preferensi akun atau mengembalikan nilai awal.
  @override
  Future<AppAppearancePreferences> load(String accountId) async =>
      _values[accountId] ?? const AppAppearancePreferences();

  /// Menyimpan preferensi akun untuk pemulihan berikutnya.
  @override
  Future<void> save(
    String accountId,
    AppAppearancePreferences preferences,
  ) async {
    _values[accountId] = preferences;
  }
}
