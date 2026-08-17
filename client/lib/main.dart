// Purpose: executable entry point for the local Flutter client baseline.

import 'package:flutter/material.dart';

import 'app.dart';
import 'core/navigation/app_routes.dart';

void main() {
  runApp(
    const CortexResearchApp(
      session: SessionState(isActive: false),
      initialPath: AppRoutes.today,
    ),
  );
}
