// Menampilkan layar audit dengan segmen Skipped by AI dan Rejected by you.
// Data skipped memakai SkippedPapersPort; rejected memakai CoreWorkflowRepository.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../core_workflows/core_workflow_repository.dart';
import 'audit_rejected_list.dart';
import 'audit_skipped_list.dart';
import 'restore_paper_port.dart';
import 'skipped_papers_port.dart';

/// Menetapkan segmen aktif pada layar audit.
enum AuditSegment { skipped, rejected }

/// Layar audit dengan dua segmen yang memuat data nyata dari port dan repo.
class AuditScreen extends StatefulWidget {
  /// Membuat layar audit dengan sumber data skipped, restore, dan repository.
  const AuditScreen({
    super.key,
    required this.repository,
    this.skippedPort = const UnavailableSkippedPapersPort(),
    this.restorePort = const UnavailableRestorePaperPort(),
    this.onOpenPaper,
    this.onBack,
  });

  final CoreWorkflowRepository repository;
  final SkippedPapersPort skippedPort;
  final RestorePaperPort restorePort;
  final ValueChanged<SkippedPaper>? onOpenPaper;
  final VoidCallback? onBack;

  @override
  State<AuditScreen> createState() => _AuditScreenState();
}

class _AuditScreenState extends State<AuditScreen> {
  AuditSegment _segment = AuditSegment.skipped;
  SkippedPapersSnapshot? _skipped;
  bool _skippedLoading = false;
  List<RejectedPaper> _rejected = const <RejectedPaper>[];
  bool _rejectedLoading = false;
  String? _rejectedError;

  @override
  void initState() {
    super.initState();
    _loadSkipped();
    _loadRejected();
  }

  /// Memuat daftar paper yang di-skip AI dari port nyata.
  Future<void> _loadSkipped() async {
    setState(() => _skippedLoading = true);
    final snapshot = await widget.skippedPort.loadSkipped();
    if (!mounted) return;
    setState(() {
      _skipped = snapshot;
      _skippedLoading = false;
    });
  }

  /// Memuat daftar paper yang ditolak pengguna dari repository Core.
  Future<void> _loadRejected() async {
    setState(() {
      _rejectedLoading = true;
      _rejectedError = null;
    });
    final result = await widget.repository.loadRecentRejected();
    if (!mounted) return;
    setState(() {
      _rejectedLoading = false;
      if (result.isReady && result.value != null) {
        _rejected = result.value!.map(_toRejectedPaper).toList(growable: false);
      } else if (result.state == CoreWorkflowState.empty) {
        _rejected = const <RejectedPaper>[];
      } else {
        _rejected = const <RejectedPaper>[];
        _rejectedError = result.message.isEmpty
            ? 'Rejected papers are not available right now.'
            : result.message;
      }
    });
  }

  RejectedPaper _toRejectedPaper(WorkflowPaper paper) => RejectedPaper(
    id: paper.id,
    title: paper.title,
    authors: paper.authors,
    category: paper.category.isEmpty ? null : paper.category,
    decidedAt: paper.updatedAt,
  );

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Scaffold(
      backgroundColor: tokens.background,
      appBar: AppBar(
        backgroundColor: tokens.background,
        foregroundColor: tokens.ink,
        leading: widget.onBack == null
            ? null
            : IconButton(
                icon: const Icon(Icons.arrow_back),
                tooltip: 'Back',
                onPressed: widget.onBack,
              ),
        title: const Text('Audit'),
      ),
      body: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 12, 20, 4),
            child: AppSegmentedControl<AuditSegment>(
              segments: const <ButtonSegment<AuditSegment>>[
                ButtonSegment(
                  value: AuditSegment.skipped,
                  label: Text('Skipped by AI'),
                ),
                ButtonSegment(
                  value: AuditSegment.rejected,
                  label: Text('Rejected by you'),
                ),
              ],
              selected: <AuditSegment>{_segment},
              onSelectionChanged: (selection) =>
                  setState(() => _segment = selection.first),
            ),
          ),
          Expanded(
            child: SingleChildScrollView(
              child: _segment == AuditSegment.skipped
                  ? AuditSkippedList(
                      snapshot: _skipped,
                      isLoading: _skippedLoading,
                      onRetry: _loadSkipped,
                      onOpenPaper: (paper) => widget.onOpenPaper?.call(paper),
                    )
                  : AuditRejectedList(
                      papers: _rejected,
                      isLoading: _rejectedLoading,
                      errorMessage: _rejectedError,
                      onRetry: _loadRejected,
                      onRestored: _loadRejected,
                      restorePort: widget.restorePort,
                    ),
            ),
          ),
        ],
      ),
    );
  }
}
