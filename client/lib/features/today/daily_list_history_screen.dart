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
    return Scaffold(
      backgroundColor: AppColors.background,
      appBar: AppBar(
        backgroundColor: AppColors.surface,
        leading: IconButton(
          icon: const Icon(Icons.arrow_back, color: AppColors.ink),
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
                color: AppColors.ink,
              ),
            ),
            Text(
              'Curation date: ${widget.targetDate}',
              style: GoogleFonts.ibmPlexMono(
                fontSize: 11,
                color: AppColors.inkSoft,
              ),
            ),
          ],
        ),
      ),
      body: _buildBody(),
    );
  }

  Widget _buildBody() {
    if (_isLoading) {
      return const Center(
        child: CircularProgressIndicator(color: AppColors.copper),
      );
    }

    if (_errorMessage != null && _papers.isEmpty) {
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(
                Icons.error_outline,
                size: 48,
                color: AppColors.terracotta,
              ),
              const SizedBox(height: 16),
              Text(
                'Could not load curation',
                style: GoogleFonts.sourceSerif4(
                  fontSize: 18,
                  fontWeight: FontWeight.w600,
                  color: AppColors.ink,
                ),
              ),
              const SizedBox(height: 8),
              Text(
                _errorMessage!,
                textAlign: TextAlign.center,
                style: GoogleFonts.ibmPlexSans(color: AppColors.inkSoft),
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
      color: AppColors.copper,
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
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
      decoration: BoxDecoration(
        color: AppColors.surface2,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: AppColors.borderSoft),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Icon(Icons.history, size: 16, color: AppColors.copper),
              const SizedBox(width: 8),
              Text(
                'Historical Triage Summary',
                style: GoogleFonts.ibmPlexMono(
                  fontSize: 11,
                  fontWeight: FontWeight.w600,
                  color: AppColors.inkSoft,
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
                    _summaryColor(item.status),
                    _summaryBackground(item.status),
                  ),
                )
                .toList(growable: false),
          ),
        ],
      ),
    );
  }

  /// Warna teks lencana ringkasan untuk setiap status paper.
  Color _summaryColor(PaperStatus status) => switch (status) {
    PaperStatus.accepted => AppColors.sage,
    PaperStatus.processing => AppColors.copper,
    PaperStatus.deferred => AppColors.steel,
    PaperStatus.rejected => AppColors.terracotta,
    PaperStatus.reportFailed => AppColors.terracotta,
    PaperStatus.selectedByAi => AppColors.copper,
    PaperStatus.newPaper => AppColors.steel,
  };

  /// Warna latar lencana ringkasan untuk setiap status paper.
  Color _summaryBackground(PaperStatus status) => switch (status) {
    PaperStatus.accepted => AppColors.sageTint,
    PaperStatus.processing => AppColors.copperTint,
    PaperStatus.deferred => AppColors.steelTint,
    PaperStatus.rejected => AppColors.terracottaTint,
    PaperStatus.reportFailed => AppColors.terracottaTint,
    PaperStatus.selectedByAi => AppColors.copperTint,
    PaperStatus.newPaper => AppColors.steelTint,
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
