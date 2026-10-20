// Purpose: menyajikan satu halaman pemilihan tawaran harian yang dibatasi sepuluh paper.

import 'package:flutter/material.dart';

import '../core_workflows/core_workflow_repository.dart';
import '../core_workflows/core_workflow_screens.dart';

class DailyListSelectionScreen extends StatelessWidget {
  const DailyListSelectionScreen({
    super.key,
    required this.repository,
    required this.targetDate,
    required this.onTriageRequested,
  });

  final CoreWorkflowRepository repository;
  final String targetDate;
  final ValueChanged<String> onTriageRequested;

  @override
  Widget build(BuildContext context) => CoreTodayWorkflowScreen(
    repository: repository,
    onTriageRequested: onTriageRequested,
    targetDate: targetDate,
    startInSelectionMode: true,
    confirmBeforeGenerate: true,
  );
}
