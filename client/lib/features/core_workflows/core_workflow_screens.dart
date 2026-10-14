// Purpose: merender alur Core khusus rilis tanpa state lokal palsu.
// Setiap state visual diturunkan dari hasil Core bertipe; kegagalan jaringan tidak pernah menjadi alur sukses yang direkayasa.

import 'package:flutter/material.dart';

import '../../core/navigation/app_routes.dart';
import '../../core/navigation/primary_navigation.dart';
import '../../core/theme/app_theme.dart';
import '../../core/utils/date_time.dart';
import '../../core/widgets/primary_navigation_shell.dart';
import '../../core/widgets/status_view.dart';
import '../today/paper_status_labels.dart';
import '../today/dashboard_models.dart';
import '../today/today_dashboard_panel.dart';
import '../today/daily_offers_summary_panel.dart';
import '../notifications/notification_deeplink.dart';
import '../notifications/notification_models.dart';
import '../report_pipeline/report_pipeline_models.dart';
import 'core_workflow_repository.dart';

part 'core_workflow_screens_manual_arxiv.dart';
part 'core_workflow_screens_manual_arxiv_sheets.dart';
part 'core_workflow_screens_audit.dart';
part 'core_workflow_screens_triage.dart';

class CoreTodayWorkflowScreen extends StatefulWidget {
  const CoreTodayWorkflowScreen({
    super.key,
    required this.repository,
    required this.onTriageRequested,
    this.startInSelectionMode = false,
    this.targetDate,
    this.onExploreRequested,
    this.onNotificationsRequested,
  });

  final CoreWorkflowRepository repository;
  final ValueChanged<String> onTriageRequested;
  final bool startInSelectionMode;
  final String? targetDate;
  final VoidCallback? onExploreRequested;
  final VoidCallback? onNotificationsRequested;

  @override
  State<CoreTodayWorkflowScreen> createState() =>
      _CoreTodayWorkflowScreenState();
}

class _CoreTodayWorkflowScreenState extends State<CoreTodayWorkflowScreen> {
  CoreWorkflowResult<DailyListSnapshot> _result =
      CoreWorkflowResult<DailyListSnapshot>.empty();
  bool _loading = true;
  CoreWorkflowResult<DashboardSummary> _summary =
      CoreWorkflowResult<DashboardSummary>.empty();
  String? _targetDate;
  bool _initializedArgs = false;
  final Set<String> _selectedPaperIds = <String>{};
  bool _generating = false;
  bool _selectionMode = false;
  String _actionMessage = '';

  @override
  void initState() {
    super.initState();
    _selectionMode = widget.startInSelectionMode;
    _load();
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_initializedArgs) {
      _initializedArgs = true;
      final args = ModalRoute.of(context)?.settings.arguments;
      if (args is String && args.isNotEmpty && _targetDate == null) {
        _targetDate = args;
        _load();
      }
    }
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    final target = widget.targetDate ?? _targetDate;
    final results = await Future.wait<Object>([
      widget.repository.loadToday(targetDate: target),
      widget.repository.loadDashboardSummary(),
    ]);
    final result = results[0] as CoreWorkflowResult<DailyListSnapshot>;
    final summary = results[1] as CoreWorkflowResult<DashboardSummary>;
    if (mounted) {
      setState(() {
        _result = result;
        _summary = summary;
        final availableIds =
            result.value?.papers.map((paper) => paper.id).toSet() ??
            const <String>{};
        _selectedPaperIds.removeWhere((id) => !availableIds.contains(id));
        if (result.value?.canSelect != true) _selectedPaperIds.clear();
        _generating = false;
        _loading = false;
      });
    }
  }

  /// Menambah atau menghapus paper dari pilihan generate batch maksimum 10.
  void _toggleSelection(String paperId, bool selected) {
    if (_generating || _result.value?.canSelect != true) return;
    setState(() {
      _actionMessage = '';
      if (selected) {
        if (_selectedPaperIds.length >= 10) {
          _actionMessage = 'Select up to 10 papers.';
          return;
        }
        _selectedPaperIds.add(paperId);
      } else {
        _selectedPaperIds.remove(paperId);
      }
    });
  }

  Future<void> _generateSelected() async {
    final snapshot = _result.value;
    if (snapshot == null ||
        !snapshot.canSelect ||
        _selectedPaperIds.isEmpty ||
        _generating) {
      return;
    }
    setState(() {
      _generating = true;
      _actionMessage = 'Queuing your selected reports...';
    });
    final result = await widget.repository.generateDailyReports(
      localDate: snapshot.localDate,
      paperIds: _selectedPaperIds.toList(growable: false),
    );
    if (!mounted) return;
    if (result.isReady) {
      final outcome = result.value!;
      _selectedPaperIds.clear();
      _actionMessage =
          '${outcome.generatedCount} reports queued, '
          '${outcome.skippedCount} rejected by you.';
      await _load();
    } else {
      setState(() {
        _generating = false;
        _actionMessage = result.message.isEmpty
            ? 'Selected reports could not be queued.'
            : result.message;
      });
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: PrimaryTopBar(
      title: Text(_selectionMode ? 'Select offers' : 'Today'),
      onNotificationsRequested: widget.onNotificationsRequested,
      actions: <Widget>[
        if (_selectionMode)
          IconButton(
            key: const ValueKey('core-today-close-selection'),
            tooltip: 'Back to Today',
            onPressed: () => Navigator.of(context).maybePop(),
            icon: const Icon(Icons.close),
          ),
      ],
    ),
    body: _loading
        ? const Center(child: CircularProgressIndicator())
        : Column(
            children: <Widget>[
              if ((_selectionMode && _result.value?.canSelect == true) ||
                  _selectedPaperIds.isNotEmpty ||
                  _actionMessage.isNotEmpty)
                _buildSelectionSurface(context),
              Expanded(
                child: RefreshIndicator(
                  onRefresh: _load,
                  child: ListView(
                    key: const ValueKey('today-dashboard-scroll-view'),
                    physics: const AlwaysScrollableScrollPhysics(),
                    padding: const EdgeInsets.symmetric(
                      horizontal: 16,
                      vertical: 14,
                    ),
                    children: <Widget>[
                      if (!_selectionMode)
                        TodayDashboardPanel(result: _summary, onRefresh: _load),
                      const SizedBox(height: 12),
                      _buildDailyOffers(context),
                    ],
                  ),
                ),
              ),
            ],
          ),
  );

  Widget _buildDailyOffers(BuildContext context) {
    final snapshot = _result.value;
    if (snapshot == null) {
      final isEmpty = _result.state == CoreWorkflowState.empty;
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          StatusView(
            label: isEmpty ? 'No offers today' : 'Offers unavailable',
            message: isEmpty
                ? 'There are no daily offers for this date.'
                : _result.message.isEmpty
                ? 'Refresh when a connection is available.'
                : _result.message,
            icon: isEmpty ? Icons.inbox_outlined : Icons.cloud_off_outlined,
          ),
          if (isEmpty) ...<Widget>[
            const SizedBox(height: 12),
            OutlinedButton.icon(
              onPressed: () =>
                  Navigator.of(context).pushNamed(AppRoutes.pending),
              icon: const Icon(Icons.schedule),
              label: const Text('Open Activity'),
            ),
            OutlinedButton.icon(
              onPressed: () => openExplore(context),
              icon: const Icon(Icons.explore_outlined),
              label: const Text('Explore new papers'),
            ),
            OutlinedButton.icon(
              onPressed: () =>
                  Navigator.of(context).pushNamed(AppRoutes.library),
              icon: const Icon(Icons.menu_book_outlined),
              label: const Text('Open Library'),
            ),
          ],
        ],
      );
    }
    final offers = snapshot.papers.take(10).toList(growable: false);
    if (_selectionMode) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Text(
            'Select today’s offers · ${snapshot.localDate}',
            key: const ValueKey('core-today-selection-date'),
            style: Theme.of(context).textTheme.titleMedium,
          ),
          if (!snapshot.canSelect)
            const Padding(
              padding: EdgeInsets.symmetric(vertical: 8),
              child: Text(
                'This daily list is expired or finalized and is read-only.',
                key: ValueKey('daily-list-read-only'),
              ),
            ),
          const SizedBox(height: 8),
          ...offers.map((paper) => _buildPaperCard(context, paper)),
        ],
      );
    }
    return DailyOffersSummaryPanel(
      snapshot: snapshot,
      onOpen: () => Navigator.of(
        context,
      ).pushNamed(AppRoutes.dailyListSelection(snapshot.localDate)),
    );
  }

  /// Bilah aksi generate untuk paper terpilih beserta status prosesnya.
  Widget _buildSelectionSurface(BuildContext context) {
    final theme = Theme.of(context);
    return Material(
      key: const ValueKey('core-today-selection-bar'),
      color: theme.colorScheme.primaryContainer,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 10, 12, 10),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Row(
              children: <Widget>[
                Expanded(
                  child: Text(
                    '${_selectedPaperIds.length} selected',
                    style: TextStyle(
                      fontWeight: FontWeight.w700,
                      color: theme.colorScheme.onPrimaryContainer,
                    ),
                  ),
                ),
                TextButton(
                  key: const ValueKey('core-today-clear-selection'),
                  onPressed: _generating
                      ? null
                      : () => setState(_selectedPaperIds.clear),
                  child: const Text('Clear'),
                ),
                const SizedBox(width: 4),
                FilledButton.icon(
                  key: const ValueKey('core-today-generate'),
                  onPressed: _generating || _selectedPaperIds.isEmpty
                      ? null
                      : _generateSelected,
                  icon: _generating
                      ? const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.auto_awesome, size: 18),
                  label: Text(
                    _generating ? 'Generating...' : 'Generate Selected',
                  ),
                ),
              ],
            ),
            if (_actionMessage.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text(
                  _actionMessage,
                  key: const ValueKey('core-today-action-status'),
                  style: TextStyle(color: theme.colorScheme.onPrimaryContainer),
                ),
              ),
          ],
        ),
      ),
    );
  }

  Widget _buildPaperCard(BuildContext context, WorkflowPaper paper) {
    final translationNotice = translationStatusNotice(paper.translationStatus);
    final statusLabel = _todayStatusLabel(paper.status);
    final decisionLabel = _decisionActorLabel(paper);
    return Card(
      key: ValueKey('core-today-card-${paper.id}'),
      margin: const EdgeInsets.only(bottom: 12),
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: () =>
            _toggleSelection(paper.id, !_selectedPaperIds.contains(paper.id)),
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              if (_selectionMode)
                Checkbox(
                  key: ValueKey('core-today-select-${paper.id}'),
                  value: _selectedPaperIds.contains(paper.id),
                  onChanged: _generating || !(_result.value?.canSelect ?? false)
                      ? null
                      : (value) => _toggleSelection(paper.id, value ?? false),
                ),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(
                      paper.title,
                      style: const TextStyle(
                        fontSize: 16,
                        fontWeight: FontWeight.bold,
                        height: 1.3,
                      ),
                    ),
                    const SizedBox(height: 6),
                    Row(
                      children: [
                        Icon(
                          Icons.people_outline,
                          size: 15,
                          color: Theme.of(context).colorScheme.onSurfaceVariant,
                        ),
                        const SizedBox(width: 6),
                        Expanded(
                          child: Text(
                            _paperSubtitle(paper),
                            style: TextStyle(
                              fontSize: 13,
                              color: Theme.of(
                                context,
                              ).colorScheme.onSurfaceVariant,
                            ),
                          ),
                        ),
                      ],
                    ),
                    if (paper.category.isNotEmpty || paper.topic.isNotEmpty)
                      Padding(
                        padding: const EdgeInsets.only(top: 8),
                        child: Wrap(
                          spacing: 6,
                          runSpacing: 6,
                          children: <Widget>[
                            if (paper.category.isNotEmpty)
                              _metaChip(paper.category),
                            if (paper.topic.isNotEmpty) _metaChip(paper.topic),
                          ],
                        ),
                      ),
                    if (statusLabel != null)
                      Padding(
                        padding: const EdgeInsets.only(top: 8),
                        child: _metaChip(statusLabel),
                      ),
                    if (_selectionMode && decisionLabel != null)
                      Padding(
                        padding: const EdgeInsets.only(top: 8),
                        child: _metaChip(decisionLabel),
                      ),
                    if (translationNotice != null)
                      Padding(
                        padding: const EdgeInsets.only(top: 8),
                        child: Text(
                          translationNotice,
                          style: TextStyle(
                            fontSize: 12,
                            fontStyle: FontStyle.italic,
                            color: Theme.of(
                              context,
                            ).colorScheme.onSurfaceVariant,
                          ),
                        ),
                      ),
                    const SizedBox(height: 10),
                    if (!_selectionMode || _result.value?.canSelect == true)
                      Row(
                        mainAxisAlignment: MainAxisAlignment.end,
                        children: [
                          TextButton.icon(
                            key: ValueKey('core-today-review-${paper.id}'),
                            onPressed: () => widget.onTriageRequested(paper.id),
                            icon: const Icon(Icons.open_in_new, size: 16),
                            label: const Text('Review paper'),
                          ),
                        ],
                      ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _metaChip(String label) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
    decoration: BoxDecoration(
      color: Theme.of(context).colorScheme.surfaceContainerHighest,
      borderRadius: BorderRadius.circular(6),
    ),
    child: Text(label, style: const TextStyle(fontSize: 11.5)),
  );
}

String? _decisionActorLabel(WorkflowPaper paper) {
  final actor = switch (paper.decisionActor) {
    'user' => 'you',
    'llm' => 'LLM',
    _ => null,
  };
  if (actor == null || paper.decision == 'undecided') return null;
  final decision = switch (paper.decision) {
    'selected' => 'Selected',
    'rejected' => 'Rejected',
    'skipped' => 'Skipped',
    _ => 'Decided',
  };
  return '$decision by $actor';
}

/// Label status berbahasa Inggris untuk kartu Today; null bila belum ditriase.
String? _todayStatusLabel(String status) {
  return switch (status) {
    'accepted' || 'report_ready' => 'Accepted',
    'processing' => 'Processing',
    'rejected' => 'Rejected',
    'deferred' => 'Deferred',
    'report_failed' => 'Failed',
    _ => null,
  };
}
