// Purpose: render the guarded triage detail flow and accessible action controls.
// Boundary: actions write only to the injected local outbox in S6-T04.

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:google_fonts/google_fonts.dart';

import '../../core/theme/app_theme.dart';
import '../today/today_models.dart';
import 'triage_models.dart';
import 'triage_view_model.dart';

class TriageScreen extends StatefulWidget {
  const TriageScreen({
    super.key,
    required this.viewModel,
    this.onReportGenerationRequested,
  });

  final TriageViewModel viewModel;
  final ValueChanged<String>? onReportGenerationRequested;

  @override
  State<TriageScreen> createState() => _TriageScreenState();
}

class _TriageScreenState extends State<TriageScreen> {
  late final TextEditingController _scoreController;
  int? _selectedScore;
  bool _abstractExpanded = false;

  TriageViewModel get viewModel => widget.viewModel;

  @override
  void initState() {
    super.initState();
    _scoreController = TextEditingController();
    _scoreController.addListener(_onScoreInputChanged);
    viewModel.addListener(_onStateChanged);
  }

  @override
  void dispose() {
    viewModel.removeListener(_onStateChanged);
    _scoreController.removeListener(_onScoreInputChanged);
    _scoreController.dispose();
    super.dispose();
  }

  void _onScoreInputChanged() {
    final parsed = int.tryParse(_scoreController.text.trim());
    if (parsed != null && parsed >= 1 && parsed <= 10) {
      if (_selectedScore != parsed) {
        setState(() => _selectedScore = parsed);
      }
    } else {
      if (_selectedScore != null) {
        setState(() => _selectedScore = null);
      }
    }
  }

  void _onStateChanged() {
    if (mounted) setState(() {});
  }

  void _selectScore(int value) {
    HapticFeedback.selectionClick();
    if (_selectedScore == value) {
      _scoreController.text = '';
    } else {
      _scoreController.text = '$value';
    }
  }

  @override
  Widget build(BuildContext context) {
    final state = viewModel.state;
    final paper = state.paper;
    final isFinal = paper.status.isFinal;
    final (catBg, catFg) = AppColors.categoryColors(paper.category);

    return Scaffold(
      appBar: AppBar(
        title: const Text('Paper Review'),
        leading: const BackButton(),
      ),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(16, 16, 16, 24),
        children: <Widget>[
          // ── Category pill ────────────────────────────────────────────
          Align(
            alignment: Alignment.centerLeft,
            child: Container(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 5),
              decoration: BoxDecoration(
                color: catBg,
                borderRadius: BorderRadius.circular(20),
              ),
              child: Text(
                paper.category,
                style: GoogleFonts.ibmPlexMono(
                  fontSize: 11.5,
                  fontWeight: FontWeight.w600,
                  color: catFg,
                  letterSpacing: 0.3,
                ),
              ),
            ),
          ),
          const SizedBox(height: 12),

          // ── Title ─────────────────────────────────────────────────────
          Text(
            paper.title,
            style: GoogleFonts.sourceSerif4(
              fontSize: 21,
              fontWeight: FontWeight.w600,
              color: AppColors.ink,
              height: 1.35,
            ),
          ),
          const SizedBox(height: 8),

          // ── Authors ───────────────────────────────────────────────────
          Text(
            paper.authors,
            style: GoogleFonts.ibmPlexSans(
              fontSize: 13.5,
              color: AppColors.inkSoft,
              height: 1.4,
            ),
          ),
          const SizedBox(height: 10),

          // ── arXiv ID & Topic row (No redundant category line) ─────────
          Wrap(
            spacing: 8,
            runSpacing: 6,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                decoration: BoxDecoration(
                  color: AppColors.surface2,
                  borderRadius: BorderRadius.circular(6),
                  border: Border.all(color: AppColors.border, width: 1),
                ),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    const Icon(
                      Icons.link_rounded,
                      size: 14,
                      color: AppColors.copper,
                    ),
                    const SizedBox(width: 5),
                    Text(
                      'arXiv:${paper.id}',
                      style: GoogleFonts.ibmPlexMono(
                        fontSize: 11.5,
                        fontWeight: FontWeight.w600,
                        color: AppColors.copper,
                        letterSpacing: 0.2,
                      ),
                    ),
                  ],
                ),
              ),
              if (paper.topic.isNotEmpty)
                Container(
                  padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                  decoration: BoxDecoration(
                    color: AppColors.surface2,
                    borderRadius: BorderRadius.circular(6),
                    border: Border.all(color: AppColors.border, width: 1),
                  ),
                  child: Text(
                    paper.topic,
                    style: GoogleFonts.ibmPlexSans(
                      fontSize: 11.5,
                      color: AppColors.inkSoft,
                    ),
                  ),
                ),
            ],
          ),
          const SizedBox(height: 20),

          // ── Divider ───────────────────────────────────────────────────
          const Divider(height: 1),
          const SizedBox(height: 16),

          // ── Abstract ──────────────────────────────────────────────────
          _AbstractSection(
            text: paper.abstractSnippet,
            expanded: _abstractExpanded,
            onToggle: () => setState(() => _abstractExpanded = !_abstractExpanded),
          ),
          const SizedBox(height: 20),

          // ── Interest score section (training help) ────────────────────
          if (viewModel.trainingHelpEnabled) ...[
            _ScoreControlsSection(
              scoreController: _scoreController,
              selectedScore: _selectedScore,
              validationError: state.validationError,
              onScoreSelected: _selectScore,
            ),
            const SizedBox(height: 16),
          ] else ...[
            Text(
              'Proxy score active; manual score optional.',
              style: GoogleFonts.ibmPlexSans(
                fontSize: 12,
                color: AppColors.inkFaint,
                fontStyle: FontStyle.italic,
              ),
            ),
            const SizedBox(height: 16),
          ],

          // ── Status banner card ────────────────────────────────────────
          Semantics(
            liveRegion: true,
            label: state.statusMessage,
            child: Container(
              decoration: BoxDecoration(
                color: isFinal
                    ? (paper.status == PaperStatus.accepted
                        ? AppColors.sageTint
                        : paper.status == PaperStatus.rejected
                            ? AppColors.terracottaTint
                            : AppColors.copperTint)
                    : AppColors.surface2,
                borderRadius: BorderRadius.circular(10),
                border: Border.all(
                  color: isFinal
                      ? (paper.status == PaperStatus.accepted
                          ? AppColors.sage
                          : paper.status == PaperStatus.rejected
                              ? AppColors.terracotta
                              : AppColors.copper)
                      : AppColors.borderSoft,
                  width: 1,
                ),
              ),
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
              child: Row(
                children: [
                  Icon(
                    isFinal
                        ? (paper.status == PaperStatus.accepted
                            ? Icons.check_circle_outline
                            : paper.status == PaperStatus.rejected
                                ? Icons.cancel_outlined
                                : Icons.schedule_outlined)
                        : Icons.info_outline,
                    size: 18,
                    color: isFinal
                        ? (paper.status == PaperStatus.accepted
                            ? AppColors.sage
                            : paper.status == PaperStatus.rejected
                                ? AppColors.terracotta
                                : AppColors.copper)
                        : AppColors.inkSoft,
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Text(
                      state.statusMessage,
                      key: const ValueKey('triage-status'),
                      style: GoogleFonts.ibmPlexSans(
                        fontSize: 12.5,
                        fontWeight: isFinal ? FontWeight.w600 : FontWeight.normal,
                        color: isFinal
                            ? (paper.status == PaperStatus.accepted
                                ? AppColors.sage
                                : paper.status == PaperStatus.rejected
                                    ? AppColors.terracotta
                                    : AppColors.copper)
                            : AppColors.inkSoft,
                        height: 1.4,
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 16),
        ],
      ),
      bottomNavigationBar: SafeArea(
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
          decoration: BoxDecoration(
            color: AppColors.surface,
            border: const Border(
              top: BorderSide(color: AppColors.border, width: 1),
            ),
            boxShadow: [
              BoxShadow(
                color: Colors.black.withOpacity(0.2),
                blurRadius: 8,
                offset: const Offset(0, -2),
              ),
            ],
          ),
          child: _buildActionBar(state),
        ),
      ),
    );
  }

  Widget _buildActionBar(TriageViewState state) {
    final isFinal = state.paper.status.isFinal;
    final disabled = isFinal || state.isBusy || state.showUndo;
    return Semantics(
      container: true,
      label: isFinal
          ? 'Paper final; aksi triase dikunci'
          : 'Aksi triase: Terima, Tolak, atau Tunda',
      child: Row(
        children: <Widget>[
          // Reject
          Expanded(
            child: OutlinedButton(
              key: const ValueKey('triage-reject'),
              onPressed: disabled ? null : () => _submitWithUndo(TriageAction.reject),
              style: OutlinedButton.styleFrom(
                foregroundColor: AppColors.terracotta,
                disabledForegroundColor: AppColors.terracotta.withOpacity(0.4),
                side: BorderSide(
                  color: disabled
                      ? AppColors.terracotta.withOpacity(0.3)
                      : AppColors.terracotta,
                  width: 1.4,
                ),
                textStyle: GoogleFonts.ibmPlexSans(
                  fontSize: 13.5,
                  fontWeight: FontWeight.w600,
                ),
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(11),
                ),
                padding: const EdgeInsets.symmetric(vertical: 14),
              ),
              child: const Text('Reject'),
            ),
          ),
          const SizedBox(width: 8),
          // Defer
          Expanded(
            child: OutlinedButton(
              key: const ValueKey('triage-defer'),
              onPressed: disabled ? null : () => _submitWithUndo(TriageAction.defer),
              style: OutlinedButton.styleFrom(
                foregroundColor: AppColors.ink,
                disabledForegroundColor: AppColors.inkFaint.withOpacity(0.4),
                side: BorderSide(
                  color: disabled
                      ? AppColors.border.withOpacity(0.4)
                      : AppColors.border,
                  width: 1.4,
                ),
                textStyle: GoogleFonts.ibmPlexSans(
                  fontSize: 13.5,
                  fontWeight: FontWeight.w600,
                ),
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(11),
                ),
                padding: const EdgeInsets.symmetric(vertical: 14),
              ),
              child: const Text('Defer'),
            ),
          ),
          const SizedBox(width: 8),
          // Accept
          Expanded(
            child: FilledButton(
              key: const ValueKey('triage-accept'),
              onPressed: disabled ? null : _acceptAndCreateReport,
              style: FilledButton.styleFrom(
                backgroundColor: AppColors.sage,
                disabledBackgroundColor: AppColors.sage.withOpacity(0.3),
                foregroundColor: AppColors.onSage,
                disabledForegroundColor: AppColors.onSage.withOpacity(0.4),
                textStyle: GoogleFonts.ibmPlexSans(
                  fontSize: 13.5,
                  fontWeight: FontWeight.w600,
                ),
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(11),
                ),
                padding: const EdgeInsets.symmetric(vertical: 14),
              ),
              child: const Text('Accept'),
            ),
          ),
        ],
      ),
    );
  }

  Future<void> _acceptAndCreateReport() async {
    HapticFeedback.lightImpact();
    await viewModel.submit(
      TriageAction.accept,
      scoreText: _scoreController.text,
    );
    if (!mounted ||
        viewModel.state.paper.status != PaperStatus.accepted ||
        widget.onReportGenerationRequested == null) {
      return;
    }
    widget.onReportGenerationRequested!(viewModel.state.paper.id);
  }

  Future<void> _submitWithUndo(TriageAction action) async {
    HapticFeedback.lightImpact();
    await viewModel.submit(action, scoreText: _scoreController.text);
    if (!mounted || !viewModel.state.showUndo) return;
    ScaffoldMessenger.of(context).hideCurrentSnackBar();
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: const Text('Aksi ditunda sementara.'),
        duration: viewModel.policy.undoWindow,
        action: SnackBarAction(
          key: const ValueKey('triage-undo'),
          label: 'Undo',
          onPressed: viewModel.undo,
        ),
      ),
    );
  }
}

// ─── Abstract section ─────────────────────────────────────────────────────────

class _AbstractSection extends StatelessWidget {
  const _AbstractSection({
    required this.text,
    required this.expanded,
    required this.onToggle,
  });

  final String text;
  final bool expanded;
  final VoidCallback onToggle;

  static const int _previewChars = 240;

  @override
  Widget build(BuildContext context) {
    final isLong = text.length > _previewChars;
    final displayText =
        (!expanded && isLong) ? '${text.substring(0, _previewChars)}…' : text;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          'Abstract',
          style: GoogleFonts.ibmPlexSans(
            fontSize: 11.5,
            fontWeight: FontWeight.w600,
            color: AppColors.inkFaint,
            letterSpacing: 0.6,
          ),
        ),
        const SizedBox(height: 8),
        Text(
          displayText,
          style: GoogleFonts.ibmPlexSans(
            fontSize: 13.5,
            color: AppColors.ink,
            height: 1.6,
          ),
        ),
        if (isLong) ...[
          const SizedBox(height: 6),
          InkWell(
            onTap: onToggle,
            borderRadius: BorderRadius.circular(4),
            child: Padding(
              padding: const EdgeInsets.symmetric(vertical: 4, horizontal: 2),
              child: Text(
                expanded ? 'Show less' : 'Show more',
                style: GoogleFonts.ibmPlexSans(
                  fontSize: 12.5,
                  fontWeight: FontWeight.w600,
                  color: AppColors.copper,
                ),
              ),
            ),
          ),
        ],
      ],
    );
  }
}

// ─── Score controls section (chips + synchronized TextField) ──────────────────

class _ScoreControlsSection extends StatelessWidget {
  const _ScoreControlsSection({
    required this.scoreController,
    required this.selectedScore,
    required this.validationError,
    required this.onScoreSelected,
  });

  final TextEditingController scoreController;
  final int? selectedScore;
  final String? validationError;
  final ValueChanged<int> onScoreSelected;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          'Interest score (1–10)',
          style: GoogleFonts.ibmPlexSans(
            fontSize: 12,
            fontWeight: FontWeight.w600,
            color: AppColors.inkSoft,
            letterSpacing: 0.3,
          ),
        ),
        const SizedBox(height: 8),
        // Ergonomic 1-10 chips row (≥40dp touch target)
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: Row(
            children: List.generate(10, (index) {
              final val = index + 1;
              final isSelected = selectedScore == val;
              return Padding(
                padding: const EdgeInsets.only(right: 6),
                child: InkWell(
                  borderRadius: BorderRadius.circular(8),
                  onTap: () => onScoreSelected(val),
                  child: AnimatedContainer(
                    duration: const Duration(milliseconds: 140),
                    width: 38,
                    height: 38,
                    alignment: Alignment.center,
                    decoration: BoxDecoration(
                      color: isSelected ? AppColors.copper : AppColors.surface2,
                      borderRadius: BorderRadius.circular(8),
                      border: Border.all(
                        color: isSelected ? AppColors.copper : AppColors.border,
                        width: isSelected ? 1.6 : 1.0,
                      ),
                    ),
                    child: Text(
                      '$val',
                      style: GoogleFonts.ibmPlexMono(
                        fontSize: 13,
                        fontWeight: FontWeight.w600,
                        color: isSelected ? AppColors.surface : AppColors.ink,
                      ),
                    ),
                  ),
                ),
              );
            }),
          ),
        ),
        const SizedBox(height: 10),
        // Synchronized TextField for direct typing and test key requirement
        TextField(
          key: const ValueKey('triage-score-field'),
          controller: scoreController,
          keyboardType: TextInputType.number,
          style: GoogleFonts.ibmPlexSans(
            fontSize: 13,
            color: AppColors.ink,
          ),
          decoration: InputDecoration(
            labelText: 'Skor minat (1-10)',
            errorText: validationError,
            isDense: true,
            contentPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
            border: OutlineInputBorder(
              borderRadius: BorderRadius.circular(8),
              borderSide: const BorderSide(color: AppColors.border),
            ),
            enabledBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(8),
              borderSide: const BorderSide(color: AppColors.border),
            ),
            focusedBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(8),
              borderSide: const BorderSide(color: AppColors.copper, width: 1.4),
            ),
          ),
        ),
      ],
    );
  }
}
