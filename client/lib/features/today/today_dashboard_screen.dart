// Purpose: menyediakan layar Today dengan ringkasan dan daftar tawaran harian.

import 'package:flutter/material.dart';

import '../core_workflows/core_workflow_repository.dart';
import '../core_workflows/core_workflow_screens.dart';

class TodayDashboardScreen extends StatelessWidget {
  const TodayDashboardScreen({
    super.key,
    required this.repository,
    required this.onTriageRequested,
    this.targetDate,
    this.onExploreRequested,
    this.onNotificationsRequested,
  });

  final CoreWorkflowRepository repository;
  final ValueChanged<String> onTriageRequested;
  final String? targetDate;
  final VoidCallback? onExploreRequested;
  final VoidCallback? onNotificationsRequested;

  @override
  Widget build(BuildContext context) => CoreTodayWorkflowScreen(
    repository: repository,
    onTriageRequested: onTriageRequested,
    targetDate: targetDate,
    onExploreRequested: onExploreRequested,
    onNotificationsRequested: onNotificationsRequested,
  );
}
