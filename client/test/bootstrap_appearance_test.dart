// Memverifikasi startup bertema tanpa jaringan dan fallback ketika cache visual rusak.
import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/main.dart';
import 'package:cortex_research_client/core/theme/app_theme.dart';
import 'package:cortex_research_client/core/theme/startup_appearance.dart';
import 'package:cortex_research_client/core/runtime/production_client_runtime.dart';

/// Menguji boundary platform tanpa membaca storage atau sesi perangkat pengembang.
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  const channel = MethodChannel('com.cortexresearch.client/appearance');
  final messenger =
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
  tearDown(() => messenger.setMockMethodCallHandler(channel, null));

  for (final palette in AppColorTheme.values) {
    for (final mode in AppThemeMode.values) {
      testWidgets(
        'bootstrap restores $palette $mode and retains theme after runtime',
        (tester) async {
          messenger.setMockMethodCallHandler(
            channel,
            (_) async => {
              'theme_mode': mode.name,
              'color_theme': palette.name,
              'font_family': 'system_sans',
              'font_size': 'medium',
            },
          );
          final runtime = Completer<ProductionClientRuntime?>();
          await tester.pumpWidget(
            CortexBootstrapApp(runtimeLoader: () => runtime.future),
          );
          await tester.pumpAndSettle();
          final expected = AppThemeTokens.forTheme(palette, mode).background;
          final scaffold = tester.widget<Scaffold>(find.byType(Scaffold));
          expect(scaffold.backgroundColor, expected);
          expect(find.byKey(const ValueKey('system-splash')), findsOneWidget);
          runtime.complete(null);
          await tester.pumpAndSettle();
          final app = tester.widget<MaterialApp>(find.byType(MaterialApp));
          expect(
            app.themeMode,
            mode == AppThemeMode.dark ? ThemeMode.dark : ThemeMode.light,
          );
          expect(
            mode == AppThemeMode.dark
                ? app.darkTheme!.scaffoldBackgroundColor
                : app.theme!.scaffoldBackgroundColor,
            expected,
          );
        },
      );
    }
  }
  for (final broken in [true, false]) {
    test(
      'startup fallback handles ${broken ? "storage failure" : "invalid catalog"}',
      () async {
        messenger.setMockMethodCallHandler(channel, (_) async {
          if (broken) throw PlatformException(code: 'unavailable');
          return {'theme_mode': 'invalid', 'color_theme': 'invalid'};
        });
        final value = await const StartupAppearanceStore().load();
        expect(value.themeMode, AppThemeMode.dark);
        expect(value.colorTheme, AppColorTheme.cortex);
      },
    );
  }
  test(
    'appearance mirror saves only visual values and clears on account boundary',
    () async {
      final calls = <MethodCall>[];
      messenger.setMockMethodCallHandler(channel, (call) async {
        calls.add(call);
        return null;
      });
      const store = StartupAppearanceStore();
      await store.save(
        const AppAppearancePreferences(colorTheme: AppColorTheme.parchment),
      );
      await store.clear();
      expect(calls.map((call) => call.method), ['save', 'clear']);
      expect((calls.first.arguments as Map).keys.toSet(), {
        'theme_mode',
        'color_theme',
        'font_family',
        'font_size',
        'background',
      });
    },
  );
}
