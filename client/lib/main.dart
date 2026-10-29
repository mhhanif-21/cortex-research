// Purpose: memulihkan sesi produksi sebelum menyusun aplikasi Flutter.
// Konfigurasi build yang tidak lengkap dimulai dalam keadaan keluar; tidak pernah jatuh ke sesi non-produksi atau menyematkan kredensial penyedia di klien.

import 'package:flutter/material.dart';

import 'app.dart';
import 'core/navigation/app_routes.dart';
import 'core/runtime/client_runtime_config.dart';
import 'core/runtime/production_client_runtime.dart';
import 'features/system/splash_screen.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const CortexBootstrapApp());
}

/// Menampilkan splash selama bootstrap runtime produksi disiapkan.
class CortexBootstrapApp extends StatefulWidget {
  /// Membuat root aplikasi tanpa memblokir render pertama.
  const CortexBootstrapApp({super.key});

  /// Menyimpan bootstrap agar rebuild tidak memulai runtime baru.
  @override
  State<CortexBootstrapApp> createState() => _CortexBootstrapAppState();
}

/// Menjaga satu proses pemulihan selama root aplikasi hidup.
class _CortexBootstrapAppState extends State<CortexBootstrapApp> {
  late final Future<ProductionClientRuntime?> _runtime = _bootstrap();

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<ProductionClientRuntime?>(
      future: _runtime,
      builder: (context, snapshot) {
        if (snapshot.connectionState != ConnectionState.done) {
          return const MaterialApp(
            debugShowCheckedModeBanner: false,
            home: SplashScreen(message: 'Preparing your workspace'),
          );
        }
        final config = ClientRuntimeConfig.fromEnvironment();
        final runtime = snapshot.data;
        return CortexResearchApp(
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
  }

  /// Menyiapkan runtime produksi; konfigurasi tidak lengkap menghasilkan null.
  Future<ProductionClientRuntime?> _bootstrap() async {
    final config = ClientRuntimeConfig.fromEnvironment();
    return ProductionClientRuntime.create(config);
  }
}
