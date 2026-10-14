// Purpose: merender daftar penemuan harian historis dengan status triase eksplisit.
// Daftar harian lampau (>24 jam) menampilkan seluruh paper terkurasi beserta status akhirnya: Accepted, Processing, Deferred, Rejected, Failed, Selected by AI, atau Skipped by AI.

import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

import '../../core/navigation/app_routes.dart';
import '../../core/theme/app_theme.dart';
import '../../core/widgets/status_view.dart';
import 'paper_status_labels.dart';
import 'today_models.dart';
import 'today_repository.dart';
part 'daily_list_history_card.dart';

class DailyListHistoryScreen extends StatefulWidget {
  const DailyListHistoryScreen({
    super.key,
    required this.targetDate,
    required this.repository,
  });

  final String targetDate;
  final TodayRepository repository;

  @override
  State<DailyListHistoryScreen> createState() => _DailyListHistoryScreenState();
}

class _DailyListHistoryScreenState extends State<DailyListHistoryScreen> {
  bool _isLoading = true;
  String? _errorMessage;
  List<DailyPaper> _papers = const <DailyPaper>[];

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _isLoading = true;
      _errorMessage = null;
    });

    final result = await widget.repository.refresh(
      targetDate: widget.targetDate,
    );
    if (!mounted) return;

    if (result.isSuccess && result.value != null) {
      setState(() {
        _isLoading = false;
        _papers = result.value!.papers;
      });
    } else {
      setState(() {
        _isLoading = false;
        _errorMessage =
            result.error?.message ?? 'Failed to load curation history';
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Scaffold(
      backgroundColor: theme.colorScheme.surfaceContainerLowest,
      appBar: AppBar(
        backgroundColor: theme.colorScheme.surface,
        leading: IconButton(
          icon: const Icon(Icons.arrow_back),
          onPressed: () => Navigator.of(context).pop(),
        ),
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'Daily Discovery',
              style: GoogleFonts.sourceSerif4(
                fontSize: 18,
                fontWeight: FontWeight.w600,
                color: theme.colorScheme.onSurface,
              ),
            ),
            Text(
              'Curation date: ${widget.targetDate}',
              style: GoogleFonts.ibmPlexMono(
                fontSize: 11,
                color: theme.colorScheme.onSurfaceVariant,
              ),
            ),
          ],
        ),
      ),
      body: _buildBody(),
    );
  }

  Widget _buildBody() {
    final theme = Theme.of(context);
    if (_isLoading) {
      return const Center(child: CircularProgressIndicator());
    }

    if (_errorMessage != null && _papers.isEmpty) {
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(
                Icons.error_outline,
                size: 48,
                color: theme.colorScheme.error,
              ),
              const SizedBox(height: 16),
              Text(
                'Could not load curation',
                style: GoogleFonts.sourceSerif4(
                  fontSize: 18,
                  fontWeight: FontWeight.w600,
                  color: theme.colorScheme.onSurface,
                ),
              ),
              const SizedBox(height: 8),
              Text(
                _errorMessage!,
                textAlign: TextAlign.center,
                style: GoogleFonts.ibmPlexSans(
                  color: theme.colorScheme.onSurfaceVariant,
                ),
              ),
              const SizedBox(height: 24),
              OutlinedButton(onPressed: _load, child: const Text('Try again')),
            ],
          ),
        ),
      );
    }

    if (_papers.isEmpty) {
      return StatusView(
        label: 'No records found',
        message: 'No curated papers recorded for ${widget.targetDate}.',
        icon: Icons.history_toggle_off,
      );
    }

    final summary = summarizePaperStatuses(_papers);

    return RefreshIndicator(
      onRefresh: _load,
      color: theme.colorScheme.primary,
      child: ListView.separated(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 16),
        itemCount: _papers.length + 1,
        separatorBuilder: (_, __) => const SizedBox(height: 14),
        itemBuilder: (context, index) {
          if (index == 0) {
            return _buildSummaryHeader(summary);
          }
          final paper = _papers[index - 1];
          return _HistoryPaperCard(paper: paper);
        },
      ),
    );
  }

  Widget _buildSummaryHeader(List<PaperStatusCount> summary) {
    final theme = Theme.of(context);
    final tokens = context.appThemeTokens;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
      decoration: BoxDecoration(
        color: theme.colorScheme.surfaceContainer,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: theme.colorScheme.outlineVariant),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(Icons.history, size: 16, color: theme.colorScheme.primary),
              const SizedBox(width: 8),
              Text(
                'Historical Triage Summary',
                style: GoogleFonts.ibmPlexMono(
                  fontSize: 11,
                  fontWeight: FontWeight.w600,
                  color: theme.colorScheme.onSurfaceVariant,
                  letterSpacing: 0.5,
                ),
              ),
            ],
          ),
          const SizedBox(height: 10),
          Wrap(
            spacing: 8,
            runSpacing: 6,
            children: summary
                .map(
                  (item) => _buildCountBadge(
                    '${item.count} ${paperStatusSummaryLabel(item.status)}',
                    _summaryColor(tokens, item.status),
                    _summaryBackground(tokens, item.status),
                  ),
                )
                .toList(growable: false),
          ),
        ],
      ),
    );
  }

  /// Warna teks lencana ringkasan untuk setiap status paper.
  Color _summaryColor(AppThemeTokens tokens, PaperStatus status) =>
      switch (status) {
        PaperStatus.accepted => tokens.sage,
        PaperStatus.processing => tokens.copper,
        PaperStatus.deferred => tokens.steel,
        PaperStatus.rejected => tokens.terracotta,
        PaperStatus.reportFailed => tokens.terracotta,
        PaperStatus.selectedByAi => tokens.copper,
        PaperStatus.newPaper => tokens.steel,
      };

  /// Warna latar lencana ringkasan untuk setiap status paper.
  Color _summaryBackground(AppThemeTokens tokens, PaperStatus status) =>
      switch (status) {
        PaperStatus.accepted => tokens.sageTint,
        PaperStatus.processing => tokens.copperTint,
        PaperStatus.deferred => tokens.steelTint,
        PaperStatus.rejected => tokens.terracottaTint,
        PaperStatus.reportFailed => tokens.terracottaTint,
        PaperStatus.selectedByAi => tokens.copperTint,
        PaperStatus.newPaper => tokens.steelTint,
      };

  Widget _buildCountBadge(String label, Color color, Color bg) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: color.withValues(alpha: 0.5)),
      ),
      child: Text(
        label,
        style: GoogleFonts.ibmPlexMono(
          fontSize: 11,
          fontWeight: FontWeight.w500,
          color: color,
        ),
      ),
    );
  }
}
