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

class _HistoryPaperCard extends StatefulWidget {
  const _HistoryPaperCard({required this.paper});

  final DailyPaper paper;

  @override
  State<_HistoryPaperCard> createState() => _HistoryPaperCardState();
}

class _HistoryPaperCardState extends State<_HistoryPaperCard> {
  bool _expanded = false;

  @override
  Widget build(BuildContext context) {
    final paper = widget.paper;
    final (catBg, catFg) = AppColors.categoryColors(paper.category);

    return Container(
      decoration: BoxDecoration(
        color: AppColors.surface,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: AppColors.border),
      ),
      clipBehavior: Clip.antiAlias,
      child: IntrinsicHeight(
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            // Category vertical color strip
            Container(
              width: 5,
              color: catBg,
            ),
            Expanded(
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    // Title
                    Text(
                      paper.title,
                      style: GoogleFonts.sourceSerif4(
                        fontSize: 15,
                        fontWeight: FontWeight.w600,
                        color: AppColors.ink,
                        height: 1.3,
                      ),
                    ),
                    const SizedBox(height: 6),

                    // Meta: Authors + Category
                    Row(
                      children: [
                        Expanded(
                          child: Text(
                            paper.authors,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: GoogleFonts.ibmPlexMono(
                              fontSize: 11,
                              color: AppColors.inkSoft,
                            ),
                          ),
                        ),
                        if (paper.category.isNotEmpty) ...[
                          const SizedBox(width: 8),
                          Container(
                            padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                            decoration: BoxDecoration(
                              color: catBg.withOpacity(0.2),
                              borderRadius: BorderRadius.circular(4),
                            ),
                            child: Text(
                              paper.category,
                              style: GoogleFonts.ibmPlexMono(
                                fontSize: 10,
                                fontWeight: FontWeight.w500,
                                color: catBg,
                              ),
                            ),
                          ),
                        ],
                      ],
                    ),
                    const SizedBox(height: 8),

                    // Abstract
                    if (paper.abstractSnippet.isNotEmpty) ...[
                      Text(
                        paper.abstractSnippet,
                        maxLines: _expanded ? 100 : 2,
                        overflow: _expanded ? TextOverflow.visible : TextOverflow.ellipsis,
                        style: GoogleFonts.ibmPlexSans(
                          fontSize: 12.5,
                          color: AppColors.inkSoft,
                          height: 1.4,
                        ),
                      ),
                      InkWell(
                        onTap: () => setState(() => _expanded = !_expanded),
                        child: Padding(
                          padding: const EdgeInsets.only(top: 4, bottom: 4),
                          child: Text(
                            _expanded ? 'Show less' : 'Show more',
                            style: GoogleFonts.ibmPlexMono(
                              fontSize: 11,
                              fontWeight: FontWeight.w500,
                              color: AppColors.copper,
                            ),
                          ),
                        ),
                      ),
                    ],

                    const SizedBox(height: 10),
                    const Divider(color: AppColors.borderSoft, height: 1),
                    const SizedBox(height: 10),

                    // Status Badge and contextual actions
                    _buildStatusFooter(context, paper),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildStatusFooter(BuildContext context, DailyPaper paper) {
    switch (paper.status) {
      case PaperStatus.accepted:
      case PaperStatus.processing:
        return Row(
          children: [
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
              decoration: BoxDecoration(
                color: AppColors.sageTint,
                borderRadius: BorderRadius.circular(6),
                border: Border.all(color: AppColors.sage.withOpacity(0.6)),
              ),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Icon(Icons.check_circle_outline, size: 14, color: AppColors.sage),
                  const SizedBox(width: 5),
                  Text(
                    'Accepted',
                    style: GoogleFonts.ibmPlexMono(
                      fontSize: 11,
                      fontWeight: FontWeight.w600,
                      color: AppColors.sage,
                    ),
                  ),
                ],
              ),
            ),
            const Spacer(),
            if (paper.reportId != null)
              FilledButton(
                style: FilledButton.styleFrom(
                  backgroundColor: AppColors.copper,
                  foregroundColor: AppColors.onCopper,
                  padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
                  minimumSize: Size.zero,
                  tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                ),
                onPressed: () {
                  Navigator.of(context).pushNamed(AppRoutes.report(paper.reportId!));
                },
                child: Text(
                  'Open Report',
                  style: GoogleFonts.ibmPlexMono(
                    fontSize: 11,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
          ],
        );

      case PaperStatus.rejected:
        return Container(
          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
          decoration: BoxDecoration(
            color: AppColors.terracottaTint,
            borderRadius: BorderRadius.circular(6),
            border: Border.all(color: AppColors.terracotta.withOpacity(0.6)),
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(Icons.close, size: 14, color: AppColors.terracotta),
              const SizedBox(width: 5),
              Text(
                'Rejected',
                style: GoogleFonts.ibmPlexMono(
                  fontSize: 11,
                  fontWeight: FontWeight.w600,
                  color: AppColors.terracotta,
                ),
              ),
            ],
          ),
        );

      case PaperStatus.deferred:
        return Row(
          children: [
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
              decoration: BoxDecoration(
                color: AppColors.steelTint,
                borderRadius: BorderRadius.circular(6),
                border: Border.all(color: AppColors.steel.withOpacity(0.6)),
              ),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Icon(Icons.schedule, size: 14, color: AppColors.steel),
                  const SizedBox(width: 5),
                  Text(
                    'Deferred to Pending',
                    style: GoogleFonts.ibmPlexMono(
                      fontSize: 11,
                      fontWeight: FontWeight.w600,
                      color: AppColors.steel,
                    ),
                  ),
                ],
              ),
            ),
            const Spacer(),
            OutlinedButton(
              style: OutlinedButton.styleFrom(
                foregroundColor: AppColors.steel,
                side: const BorderSide(color: AppColors.steel, width: 1),
                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
                minimumSize: Size.zero,
                tapTargetSize: MaterialTapTargetSize.shrinkWrap,
              ),
              onPressed: () {
                Navigator.of(context).pushNamed(AppRoutes.pending);
              },
              child: Text(
                'View in Pending',
                style: GoogleFonts.ibmPlexMono(
                  fontSize: 11,
                  fontWeight: FontWeight.w500,
                ),
              ),
            ),
          ],
        );

      case PaperStatus.newPaper:
        // On a historical list, an un-triaged paper was not selected by the AI autonomous cycle
        return Container(
          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
          decoration: BoxDecoration(
            color: AppColors.copperTint,
            borderRadius: BorderRadius.circular(6),
            border: Border.all(color: AppColors.copper.withOpacity(0.5)),
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(Icons.auto_awesome, size: 14, color: AppColors.copper),
              const SizedBox(width: 5),
              Text(
                'Skipped by AI (Not selected for report)',
                style: GoogleFonts.ibmPlexMono(
                  fontSize: 11,
                  fontWeight: FontWeight.w500,
                  color: AppColors.copper,
                ),
              ),
            ],
          ),
        );
    }
  }
}
