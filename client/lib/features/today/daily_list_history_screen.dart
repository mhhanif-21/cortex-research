// Purpose: render historical daily discovery lists with explicit triage statuses.
// Upstream requirement: past daily lists (>24h) display all curated papers and
// their final status: Accepted, Deferred, Rejected, or Skipped by AI.

import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

import '../../core/navigation/app_routes.dart';
import '../../core/theme/app_theme.dart';
import '../../core/widgets/status_view.dart';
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

    final result = await widget.repository.refresh(targetDate: widget.targetDate);
    if (!mounted) return;

    if (result.isSuccess && result.value != null) {
      setState(() {
        _isLoading = false;
        _papers = result.value!.papers;
      });
    } else {
      setState(() {
        _isLoading = false;
        _errorMessage = result.error?.message ?? 'Failed to load curation history';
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
              const Icon(Icons.error_outline, size: 48, color: AppColors.terracotta),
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
              OutlinedButton(
                onPressed: _load,
                child: const Text('Try again'),
              ),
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

    final acceptedCount = _papers.where((p) => p.status == PaperStatus.accepted || p.status == PaperStatus.processing).length;
    final deferredCount = _papers.where((p) => p.status == PaperStatus.deferred).length;
    final rejectedCount = _papers.where((p) => p.status == PaperStatus.rejected).length;
    final skippedCount = _papers.where((p) => p.status == PaperStatus.newPaper).length;

    return RefreshIndicator(
      onRefresh: _load,
      color: AppColors.copper,
      child: ListView.separated(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 16),
        itemCount: _papers.length + 1,
        separatorBuilder: (_, __) => const SizedBox(height: 14),
        itemBuilder: (context, index) {
          if (index == 0) {
            return _buildSummaryHeader(
              accepted: acceptedCount,
              deferred: deferredCount,
              rejected: rejectedCount,
              skipped: skippedCount,
            );
          }
          final paper = _papers[index - 1];
          return _HistoryPaperCard(paper: paper);
        },
      ),
    );
  }

  Widget _buildSummaryHeader({
    required int accepted,
    required int deferred,
    required int rejected,
    required int skipped,
  }) {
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
            children: [
              _buildCountBadge('$accepted Accepted', AppColors.sage, AppColors.sageTint),
              _buildCountBadge('$deferred Deferred', AppColors.steel, AppColors.steelTint),
              _buildCountBadge('$rejected Rejected', AppColors.terracotta, AppColors.terracottaTint),
              _buildCountBadge('$skipped Skipped by AI', AppColors.copper, AppColors.copperTint),
            ],
          ),
        ],
      ),
    );
  }

  Widget _buildCountBadge(String label, Color color, Color bg) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: color.withOpacity(0.5)),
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

