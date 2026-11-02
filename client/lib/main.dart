// Purpose: memulihkan sesi produksi sebelum menyusun aplikasi Flutter.
// Konfigurasi build yang tidak lengkap dimulai dalam keadaan keluar; tidak pernah jatuh ke sesi non-produksi atau menyematkan kredensial penyedia di klien.

import 'package:flutter/material.dart';

import 'app.dart';
import 'core/theme/app_theme.dart';
import 'core/theme/startup_appearance.dart';
import 'core/navigation/app_routes.dart';
import 'core/runtime/client_runtime_config.dart';
import 'core/runtime/production_client_runtime.dart';
import 'features/system/splash_screen.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final appearance = await const StartupAppearanceStore().load();
  runApp(CortexBootstrapApp(initialAppearance: appearance));
}

/// Menampilkan splash selama bootstrap runtime produksi disiapkan.
class CortexBootstrapApp extends StatefulWidget {
  /// Membuat root aplikasi tanpa memblokir render pertama.
  const CortexBootstrapApp({
    super.key,
    this.appearanceStore = const StartupAppearanceStore(),
    this.runtimeLoader,
    this.initialAppearance,
  });
  final AppAppearancePreferences? initialAppearance;
  final StartupAppearanceStore appearanceStore;
  final Future<ProductionClientRuntime?> Function()? runtimeLoader;

  /// Menyimpan bootstrap agar rebuild tidak memulai runtime baru.
  @override
  State<CortexBootstrapApp> createState() => _CortexBootstrapAppState();
}

/// Menjaga satu proses pemulihan selama root aplikasi hidup.
class _CortexBootstrapAppState extends State<CortexBootstrapApp> {
  late final Future<ProductionClientRuntime?> _runtime =
      widget.runtimeLoader?.call() ?? _bootstrap();
  late final Future<AppAppearancePreferences> _appearance =
      widget.initialAppearance == null
      ? widget.appearanceStore.load()
      : Future.value(widget.initialAppearance);

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<AppAppearancePreferences>(
      future: _appearance,
      builder: (context, visual) {
        final preferences = visual.data ?? const AppAppearancePreferences();
        return FutureBuilder<ProductionClientRuntime?>(
          future: _runtime,
          builder: (context, snapshot) {
            if (snapshot.connectionState != ConnectionState.done ||
                visual.connectionState != ConnectionState.done) {
              return MaterialApp(
                debugShowCheckedModeBanner: false,
                theme: AppTheme.forPreferences(preferences),
                home: const SplashScreen(message: 'Preparing your workspace'),
              );
            }
            final config = ClientRuntimeConfig.fromEnvironment();
            final runtime = snapshot.data;
            return CortexResearchApp(
              initialAppearance: preferences,
              session:
                  runtime?.sessionState ??
                  const SessionState(isActive: false, isSetupComplete: false),
              initialPath: AppRoutes.today,
              productionRuntime: runtime,
              runtimeConfigurationError: config.validationError,
              loginGateMessage: runtime?.loginGateMessage,
            );
          },
        );
      },
    );
  }

  /// Menyiapkan runtime produksi; konfigurasi tidak lengkap menghasilkan null.
  Future<ProductionClientRuntime?> _bootstrap() async {
    final config = ClientRuntimeConfig.fromEnvironment();
    return ProductionClientRuntime.create(config);
  }
}
