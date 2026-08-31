// Purpose: restore the production session before composing the Flutter app.
// Boundary: incomplete build configuration starts signed out; it never falls
// back to a non-production session or embeds provider credentials in the client.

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
      enableLocalFallback: false,
      runtimeConfigurationError: config.validationError,
      loginGateMessage: runtime?.loginGateMessage,
    ),
  );
}
