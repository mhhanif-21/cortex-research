// Purpose: merender daftar penemuan harian historis dengan status triase eksplisit.
// Daftar harian lampau menampilkan seluruh paper terkurasi beserta status akhirnya.
// Seluruh tampilan memakai komponen bersama core/ui dan token tema aktif.

import 'package:flutter/material.dart';
import '../../core/ui/research_design.dart';

import '../../core/navigation/app_routes.dart';
import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_rows.dart';
import '../../core/ui/app_state_views.dart';
import 'paper_status_labels.dart';
import 'today_models.dart';
import 'today_repository.dart';
part 'daily_list_history_card.dart';

/// Layar riwayat kurasi harian untuk tanggal tertentu.
class DailyListHistoryScreen extends StatefulWidget {
  /// Membuat layar riwayat dengan tanggal target dan repositori nyata.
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
  TodaySnapshot? _snapshot;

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
        _snapshot = result.value;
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
    final tokens = context.appThemeTokens;
    return Scaffold(
      backgroundColor: tokens.background,
      appBar: AppBar(
        backgroundColor: tokens.background,
        toolbarHeight: 96,
        leading: IconButton(
          icon: const Icon(Icons.arrow_back),
          onPressed: () => Navigator.of(context).pop(),
        ),
        title: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(
              'Daily Discovery',
              style: researchTitleStyle(context, size: 32),
            ),
            Text(
              'Curation date: ${widget.targetDate}',
              style: TextStyle(fontSize: 11, color: tokens.inkSoft),
            ),
          ],
        ),
      ),
      body: _buildBody(context),
    );
  }

  Widget _buildBody(BuildContext context) {
    if (_isLoading) {
      return const Padding(
        padding: EdgeInsets.symmetric(horizontal: 16, vertical: 16),
        child: AppSkeletonList(rows: 4),
      );
    }

    if (_errorMessage != null && _papers.isEmpty) {
      return AppErrorState(
        title: 'Could not load curation',
        message: _errorMessage!,
        onRetry: _load,
      );
    }

    if (_papers.isEmpty) {
      return AppEmptyState(
        icon: Icons.history_toggle_off,
        title: 'No records found',
        message: 'No curated papers recorded for ${widget.targetDate}.',
      );
    }

    final summary = summarizePaperStatuses(_papers);

    return RefreshIndicator(
      onRefresh: _load,
      child: ListView.separated(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 16),
        itemCount: _papers.length + 1,
        separatorBuilder: (_, __) => const SizedBox(height: 14),
        itemBuilder: (context, index) {
          if (index == 0) {
            return _buildSummaryHeader(context, summary);
          }
          final paper = _papers[index - 1];
          return _HistoryPaperCard(paper: paper);
        },
      ),
    );
  }

  /// Header ringkasan jumlah paper per status memakai chip bersama.
  Widget _buildSummaryHeader(
    BuildContext context,
    List<PaperStatusCount> summary,
  ) {
    final tokens = context.appThemeTokens;
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: tokens.copperTint,
        borderRadius: BorderRadius.circular(26),
        border: Border.all(color: tokens.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          const AppSectionHeader(title: 'Paper selection summary'),
          Text(
            '${_papers.length}',
            style: researchTitleStyle(context, size: 48),
          ),
          Text('papers in this list', style: TextStyle(color: tokens.ink2)),
          const SizedBox(height: 16),
          if (_snapshot?.canSelect == true &&
              (_snapshot?.expiresAt == null ||
                  DateTime.now().toUtc().isBefore(_snapshot!.expiresAt!)))
            FilledButton(
              key: const ValueKey('history-select-papers'),
              onPressed: () => Navigator.of(
                context,
              ).pushNamed(AppRoutes.dailyListSelection(widget.targetDate)),
              child: const Text('Select papers'),
            ),
          Wrap(
            spacing: 8,
            runSpacing: 6,
            children: summary
                .map(
                  (item) => AppChip(
                    label:
                        '${item.count} ${paperStatusSummaryLabel(item.status)}',
                    dotColor: statusDotColor(tokens, item.status),
                  ),
                )
                .toList(growable: false),
          ),
        ],
      ),
    );
  }
}
