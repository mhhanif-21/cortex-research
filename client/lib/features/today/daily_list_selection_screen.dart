// Purpose: menyajikan satu halaman pemilihan tawaran harian yang dibatasi sepuluh paper.

import 'package:flutter/material.dart';

import '../core_workflows/core_workflow_repository.dart';
import '../core_workflows/core_workflow_screens.dart';
import '../format_studio/studio_repository.dart';

class DailyListSelectionScreen extends StatelessWidget {
  const DailyListSelectionScreen({
    super.key,
    required this.repository,
    required this.targetDate,
    required this.onTriageRequested,
    this.formatRepository,
    this.onCreateFormat,
  });

  final CoreWorkflowRepository repository;
  final String targetDate;
  final StudioRepository? formatRepository;
  final Future<void> Function()? onCreateFormat;
  final ValueChanged<String> onTriageRequested;

  @override
  Widget build(BuildContext context) => CoreTodayWorkflowScreen(
    repository: repository,
    formatRepository: formatRepository,
    onCreateFormat: onCreateFormat,
    onTriageRequested: onTriageRequested,
    targetDate: targetDate,
    startInSelectionMode: true,
    confirmBeforeGenerate: true,
  );
}
