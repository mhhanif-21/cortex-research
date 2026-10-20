// Menampilkan detail paper yang di-skip AI sesuai board SkippedDetail.
// Seluruh data diambil dari SkippedPapersPort nyata tanpa mengarang alasan.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_state_views.dart';
import 'audit_widgets.dart';
import 'skipped_papers_port.dart';

/// Layar detail paper skipped beserta alasan dan abstraknya.
class AuditSkippedDetailScreen extends StatefulWidget {
  /// Membuat layar detail dengan id paper, port skipped, dan aksi lanjutan.
  const AuditSkippedDetailScreen({
    super.key,
    required this.paperId,
    this.skippedPort = const UnavailableSkippedPapersPort(),
    this.onGenerateReport,
    this.onOpenArxiv,
    this.onBack,
  });

  final String paperId;
  final SkippedPapersPort skippedPort;
  final void Function(SkippedPaper paper)? onGenerateReport;
  final void Function(SkippedPaper paper)? onOpenArxiv;
  final VoidCallback? onBack;

  @override
  State<AuditSkippedDetailScreen> createState() =>
      _AuditSkippedDetailScreenState();
}

class _AuditSkippedDetailScreenState extends State<AuditSkippedDetailScreen> {
  SkippedPapersSnapshot? _snapshot;
  bool _loading = true;
  bool _expandedAbstract = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  /// Memuat snapshot skipped lalu mencari paper yang diminta.
  Future<void> _load() async {
    setState(() => _loading = true);
    final snapshot = await widget.skippedPort.loadSkipped();
    if (!mounted) return;
    setState(() {
      _snapshot = snapshot;
      _loading = false;
    });
  }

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
        title: const Text('Skipped by AI'),
      ),
      body: SafeArea(child: _buildBody(context)),
    );
  }

  Widget _buildBody(BuildContext context) {
    if (_loading) {
      return const Center(child: CircularProgressIndicator());
    }
    final snapshot = _snapshot;
    final paper = snapshot?.findPaper(widget.paperId);
    if (snapshot == null || !snapshot.isReady || paper == null) {
      return AppEmptyState(
        key: const ValueKey('audit-skipped-detail-unavailable'),
        icon: Icons.auto_awesome_outlined,
        title: 'Skipped paper',
        message: snapshot == null || snapshot.message.isEmpty
            ? 'This skipped paper is not available yet.'
            : snapshot.message,
        actionLabel: 'Try again',
        onAction: _load,
      );
    }
    final tokens = context.appThemeTokens;
    final abstractText = paper.abstractText?.trim();
    return SingleChildScrollView(
      key: const ValueKey('audit-skipped-detail'),
      padding: const EdgeInsets.fromLTRB(20, 16, 20, 32),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Row(
            children: <Widget>[
              if (paper.category != null && paper.category!.isNotEmpty) ...[
                AppChip(label: paper.category!),
                const SizedBox(width: 8),
              ],
              if (paper.arxivId != null && paper.arxivId!.isNotEmpty)
                Flexible(
                  child: Text(
                    'arXiv ${paper.arxivId}',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 12, color: tokens.inkSoft),
                  ),
                ),
            ],
          ),
          const SizedBox(height: 10),
          AppChip(label: 'Skipped by AI', tone: AppChipTone.status),
          const SizedBox(height: 10),
          Text(
            paper.title,
            style: TextStyle(
              fontSize: 22,
              fontWeight: FontWeight.w700,
              height: 1.3,
              color: tokens.ink,
            ),
          ),
          if (paper.authors.isNotEmpty) ...<Widget>[
            const SizedBox(height: 6),
            Text(
              paper.authors.join(', '),
              style: TextStyle(fontSize: 13.5, color: tokens.ink2),
            ),
          ],
          if (paper.dailyListDate != null) ...<Widget>[
            const SizedBox(height: 8),
            Text(
              'Daily list of ${auditShortDate(paper.dailyListDate!)} · closed',
              style: TextStyle(fontSize: 12.5, color: tokens.inkSoft),
            ),
          ],
          const SizedBox(height: 20),
          Text(
            'Why AI skipped it',
            style: TextStyle(
              fontSize: 15,
              fontWeight: FontWeight.w700,
              color: tokens.ink,
            ),
          ),
          const SizedBox(height: 6),
          Text(
            _skipExplanation(paper),
            key: ValueKey('audit-reason-${paper.paperId}'),
            style: TextStyle(fontSize: 14, height: 1.5, color: tokens.ink2),
          ),
          const SizedBox(height: 20),
          Text(
            'Abstract',
            style: TextStyle(
              fontSize: 15,
              fontWeight: FontWeight.w700,
              color: tokens.ink,
            ),
          ),
          const SizedBox(height: 6),
          Text(
            abstractText == null || abstractText.isEmpty
                ? 'Abstract is not available for this paper yet.'
                : abstractText,
            maxLines: _expandedAbstract ? null : 4,
            overflow: _expandedAbstract ? null : TextOverflow.ellipsis,
            style: TextStyle(fontSize: 14, height: 1.5, color: tokens.ink2),
          ),
          if (abstractText != null &&
              abstractText.isNotEmpty &&
              !_expandedAbstract) ...<Widget>[
            const SizedBox(height: 6),
            AppTextLink(
              label: 'Read full abstract',
              onPressed: () => setState(() => _expandedAbstract = true),
            ),
          ],
          if (paper.formatLabel != null &&
              paper.formatLabel!.isNotEmpty) ...<Widget>[
            const SizedBox(height: 20),
            Text(
              'Format',
              style: TextStyle(
                fontSize: 15,
                fontWeight: FontWeight.w700,
                color: tokens.ink,
              ),
            ),
            const SizedBox(height: 6),
            AppChip(label: paper.formatLabel!, tone: AppChipTone.format),
          ],
          const SizedBox(height: 24),
          AppPrimaryButton(
            key: const ValueKey('audit-skipped-generate'),
            label: 'Generate report anyway',
            expand: true,
            onPressed: widget.onGenerateReport == null
                ? null
                : () => widget.onGenerateReport!(paper),
          ),
          const SizedBox(height: 10),
          AppPrimaryButton(
            key: const ValueKey('audit-skipped-open-arxiv'),
            label: 'Open on arXiv',
            tone: AppButtonTone.secondary,
            expand: true,
            onPressed: widget.onOpenArxiv == null
                ? null
                : () => widget.onOpenArxiv!(paper),
          ),
        ],
      ),
    );
  }

  /// Menyusun penjelasan skip dari alasan nyata dan konteks peringkat.
  String _skipExplanation(SkippedPaper paper) {
    final reason = paper.reason?.trim();
    final base = reason == null || reason.isEmpty
        ? 'AI skipped this paper when the daily list closed.'
        : reason;
    final selectedCount = paper.selectedCount;
    if (selectedCount == null) return base;
    return '$base It was ranked below the $selectedCount papers AI selected '
        'for that day.';
  }
}
