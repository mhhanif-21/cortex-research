// Purpose: memulihkan sesi produksi sebelum menyusun aplikasi Flutter.
// Konfigurasi build yang tidak lengkap dimulai dalam keadaan keluar; tidak pernah jatuh ke sesi non-produksi atau menyematkan kredensial penyedia di klien.

import 'package:flutter/material.dart';

import 'app.dart';
import 'core/navigation/app_routes.dart';
import 'core/runtime/client_runtime_config.dart';
import 'core/runtime/production_client_runtime.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final config = ClientRuntimeConfig.fromEnvironment();
  final runtime = await ProductionClientRuntime.create(config);
  runApp(
    CortexResearchApp(
      session:
          runtime?.sessionState ??
          const SessionState(isActive: false, isSetupComplete: false),
      initialPath: AppRoutes.today,
      productionRuntime: runtime,
      runtimeConfigurationError: config.validationError,
      loginGateMessage: runtime?.loginGateMessage,
    ),
  );
}
