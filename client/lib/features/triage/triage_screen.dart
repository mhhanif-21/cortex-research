// Purpose: render the guarded triage detail flow and accessible action controls.
// Boundary: actions write only to the injected local outbox in S6-T04.

import 'package:flutter/material.dart';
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
  // Score chip selection (1-10); null = no selection
  int? _selectedScore;
  bool _abstractExpanded = false;

  TriageViewModel get viewModel => widget.viewModel;

  @override
  void initState() {
    super.initState();
    viewModel.addListener(_onStateChanged);
  }

  @override
  void dispose() {
    viewModel.removeListener(_onStateChanged);
    super.dispose();
  }

  void _onStateChanged() {
    if (mounted) setState(() {});
  }

  // Chip selection maps to scoreText for ViewModel
  String get _scoreText => _selectedScore?.toString() ?? '';

  @override
  Widget build(BuildContext context) {
    final state = viewModel.state;
    final paper = state.paper;
    final (catBg, catFg) = AppColors.categoryColors(paper.category);

    return Scaffold(
      appBar: AppBar(
        title: const Text('Paper Review'),
        leading: const BackButton(),
      ),
      body: ListView(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 20),
        children: <Widget>[
          // ── Category pill ────────────────────────────────────────────
          Align(
            alignment: Alignment.centerLeft,
            child: Container(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
              decoration: BoxDecoration(
                color: catBg,
                borderRadius: BorderRadius.circular(20),
              ),
              child: Text(
                paper.category,
                style: GoogleFonts.ibmPlexMono(
                  fontSize: 11,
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
              fontSize: 20,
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
              fontSize: 13,
              color: AppColors.inkSoft,
              height: 1.4,
            ),
          ),
          const SizedBox(height: 6),

          // ── arXiv ID (using paper.id as identifier) ───────────────────
          Text(
            paper.id,
            style: GoogleFonts.ibmPlexMono(
              fontSize: 11,
              color: AppColors.inkFaint,
              letterSpacing: 0.2,
            ),
          ),
          const SizedBox(height: 6),

          // ── Category metadata line ────────────────────────────────────
          Row(
            children: [
              Text(
                'Category: ',
                style: GoogleFonts.ibmPlexSans(
                  fontSize: 12,
                  color: AppColors.inkSoft,
                ),
              ),
              Text(
                paper.category,
                style: GoogleFonts.ibmPlexMono(
                  fontSize: 12,
                  color: catBg,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ],
          ),
          if (paper.topic.isNotEmpty) ...[
            const SizedBox(height: 2),
            Row(
              children: [
                Text(
                  'Topic: ',
                  style: GoogleFonts.ibmPlexSans(
                    fontSize: 12,
                    color: AppColors.inkSoft,
                  ),
                ),
                Expanded(
                  child: Text(
                    paper.topic,
                    style: GoogleFonts.ibmPlexSans(
                      fontSize: 12,
                      color: AppColors.inkSoft,
                    ),
                  ),
                ),
              ],
            ),
          ],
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

          // ── Interest score chips (training help) ──────────────────────
          if (viewModel.trainingHelpEnabled) ...[
            _ScoreChipsSection(
              selected: _selectedScore,
              onSelected: (v) => setState(() => _selectedScore = v),
            ),
            const SizedBox(height: 4),
          ] else ...[
            Text(
              'Proxy score active; manual score optional.',
              style: GoogleFonts.ibmPlexSans(
                fontSize: 12,
                color: AppColors.inkFaint,
                fontStyle: FontStyle.italic,
              ),
            ),
            const SizedBox(height: 12),
          ],

          // ── Status card ───────────────────────────────────────────────
          Semantics(
            liveRegion: true,
            label: state.statusMessage,
            child: Container(
              decoration: BoxDecoration(
                color: AppColors.surface2,
                borderRadius: BorderRadius.circular(10),
                border: Border.all(color: AppColors.borderSoft, width: 1),
              ),
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
              child: Text(
                state.statusMessage,
                key: const ValueKey('triage-status'),
                style: GoogleFonts.ibmPlexSans(
                  fontSize: 12,
                  color: AppColors.inkSoft,
                  height: 1.5,
                ),
              ),
            ),
          ),
          const SizedBox(height: 20),

          // ── Action buttons ────────────────────────────────────────────
          _buildActionBar(state),
          const SizedBox(height: 24),
        ],
      ),
    );
  }

  Widget _buildActionBar(TriageViewState state) {
    final isFinal = state.paper.status.isFinal;
    final disabled = isFinal || state.isBusy || state.showUndo;
    return Semantics(
      container: true,
      label: isFinal
          ? 'Paper finalised; triage actions locked'
          : 'Triage actions: Accept, Reject, or Defer',
      child: Row(
        children: <Widget>[
          // Reject
          Expanded(
            child: _ScaleButton(
              onTap: disabled ? null : () => _submitWithUndo(TriageAction.reject),
              child: OutlinedButton(
                key: const ValueKey('triage-reject'),
                onPressed: disabled ? null : () => _submitWithUndo(TriageAction.reject),
                style: OutlinedButton.styleFrom(
                  foregroundColor: AppColors.terracotta,
                  side: const BorderSide(color: AppColors.terracotta, width: 1.4),
                  textStyle: GoogleFonts.ibmPlexSans(
                    fontSize: 13.5,
                    fontWeight: FontWeight.w600,
                  ),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(11),
                  ),
                  padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 13),
                ),
                child: const Text('Reject'),
              ),
            ),
          ),
          const SizedBox(width: 8),
          // Defer
          Expanded(
            child: _ScaleButton(
              onTap: disabled ? null : () => _submitWithUndo(TriageAction.defer),
              child: OutlinedButton(
                key: const ValueKey('triage-defer'),
                onPressed: disabled ? null : () => _submitWithUndo(TriageAction.defer),
                style: OutlinedButton.styleFrom(
                  textStyle: GoogleFonts.ibmPlexSans(
                    fontSize: 13.5,
                    fontWeight: FontWeight.w600,
                  ),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(11),
                  ),
                  padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 13),
                ),
                child: const Text('Defer'),
              ),
            ),
          ),
          const SizedBox(width: 8),
          // Accept
          Expanded(
            child: _ScaleButton(
              onTap: disabled ? null : _acceptAndCreateReport,
              child: FilledButton(
                key: const ValueKey('triage-accept'),
                onPressed: disabled ? null : _acceptAndCreateReport,
                style: FilledButton.styleFrom(
                  backgroundColor: AppColors.sage,
                  foregroundColor: AppColors.onSage,
                  textStyle: GoogleFonts.ibmPlexSans(
                    fontSize: 13.5,
                    fontWeight: FontWeight.w600,
                  ),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(11),
                  ),
                  padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 13),
                ),
                child: const Text('Accept'),
              ),
            ),
          ),
        ],
      ),
    );
  }

  Future<void> _acceptAndCreateReport() async {
    await viewModel.submit(
      TriageAction.accept,
      scoreText: _scoreText,
    );
    if (!mounted ||
        viewModel.state.paper.status != PaperStatus.accepted ||
        widget.onReportGenerationRequested == null) {
      return;
    }
    widget.onReportGenerationRequested!(viewModel.state.paper.id);
  }

  Future<void> _submitWithUndo(TriageAction action) async {
    await viewModel.submit(action, scoreText: _scoreText);
    if (!mounted || !viewModel.state.showUndo) return;
    ScaffoldMessenger.of(context).hideCurrentSnackBar();
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: const Text('Action temporarily held.'),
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
            fontSize: 11,
            fontWeight: FontWeight.w600,
            color: AppColors.inkFaint,
            letterSpacing: 0.6,
          ),
        ),
        const SizedBox(height: 6),
        Text(
          displayText,
          style: GoogleFonts.ibmPlexSans(
            fontSize: 13.5,
            color: AppColors.ink,
            height: 1.6,
          ),
        ),
        if (isLong) ...[
          const SizedBox(height: 4),
          GestureDetector(
            onTap: onToggle,
            child: Text(
              expanded ? 'Show less' : 'Show more',
              style: GoogleFonts.ibmPlexSans(
                fontSize: 12.5,
                fontWeight: FontWeight.w600,
                color: AppColors.copper,
              ),
            ),
          ),
        ],
      ],
    );
  }
}

// ─── Score chips section ──────────────────────────────────────────────────────

class _ScoreChipsSection extends StatelessWidget {
  const _ScoreChipsSection({
    required this.selected,
    required this.onSelected,
  });

  final int? selected;
  final ValueChanged<int?> onSelected;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          'Interest score (1–10)',
          style: GoogleFonts.ibmPlexSans(
            fontSize: 11,
            fontWeight: FontWeight.w600,
            color: AppColors.inkFaint,
            letterSpacing: 0.6,
          ),
        ),
        const SizedBox(height: 8),
        Wrap(
          spacing: 6,
          runSpacing: 6,
          children: List.generate(10, (index) {
            final value = index + 1;
            final isSelected = selected == value;
            return _ScoreChip(
              value: value,
              isSelected: isSelected,
              onTap: () => onSelected(isSelected ? null : value),
            );
          }),
        ),
        const SizedBox(height: 12),
      ],
    );
  }
}

class _ScoreChip extends StatelessWidget {
  const _ScoreChip({
    required this.value,
    required this.isSelected,
    required this.onTap,
  });

  final int value;
  final bool isSelected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      onTap: onTap,
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 140),
        width: 32,
        height: 32,
        alignment: Alignment.center,
        decoration: BoxDecoration(
          color: AppColors.surface2,
          borderRadius: BorderRadius.circular(7),
          border: Border.all(
            color: isSelected ? AppColors.copper : AppColors.border,
            width: isSelected ? 1.8 : 1.2,
          ),
        ),
        child: Text(
          '$value',
          style: GoogleFonts.ibmPlexMono(
            fontSize: 12,
            fontWeight: FontWeight.w600,
            color: isSelected ? AppColors.copper : AppColors.inkSoft,
          ),
        ),
      ),
    );
  }
}

// ─── Scale feedback wrapper ───────────────────────────────────────────────────

class _ScaleButton extends StatefulWidget {
  const _ScaleButton({required this.child, this.onTap});

  final Widget child;
  final VoidCallback? onTap;

  @override
  State<_ScaleButton> createState() => _ScaleButtonState();
}

class _ScaleButtonState extends State<_ScaleButton>
    with SingleTickerProviderStateMixin {
  late final AnimationController _ctrl = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 90),
    lowerBound: 0.96,
    upperBound: 1.0,
    value: 1.0,
  );

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  Future<void> _press() async {
    if (widget.onTap == null) return;
    await _ctrl.reverse();
    await _ctrl.forward();
    widget.onTap?.call();
  }

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      onTap: widget.onTap != null ? _press : null,
      child: AnimatedBuilder(
        animation: _ctrl,
        builder: (context, child) =>
            Transform.scale(scale: _ctrl.value, child: child),
        child: widget.child,
      ),
    );
  }
}
