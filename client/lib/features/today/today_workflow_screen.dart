// Bagian dari core_workflow_screens.dart: layar Today dan tawaran harian.
// Seluruh state diturunkan dari hasil repositori nyata tanpa data palsu.

part of '../core_workflows/core_workflow_screens.dart';

/// Layar Today dengan ringkasan riset, tawaran harian, dan pemilihan batch.
class CoreTodayWorkflowScreen extends StatefulWidget {
  /// Membuat layar Today dengan repositori nyata dan callback navigasi.
  const CoreTodayWorkflowScreen({
    super.key,
    required this.repository,
    required this.onTriageRequested,
    this.startInSelectionMode = false,
    this.targetDate,
    this.onExploreRequested,
    this.onNotificationsRequested,
    this.confirmBeforeGenerate = false,
    this.formatRepository,
    this.onCreateFormat,
  });

  final CoreWorkflowRepository repository;
  final ValueChanged<String> onTriageRequested;
  final bool startInSelectionMode;
  final String? targetDate;
  final VoidCallback? onExploreRequested;
  final VoidCallback? onNotificationsRequested;
  final bool confirmBeforeGenerate;
  final StudioRepository? formatRepository;
  final Future<void> Function()? onCreateFormat;

  @override
  State<CoreTodayWorkflowScreen> createState() =>
      _CoreTodayWorkflowScreenState();
}

class _CoreTodayWorkflowScreenState extends State<CoreTodayWorkflowScreen>
    with WidgetsBindingObserver {
  CoreWorkflowResult<DailyListSnapshot> _result =
      CoreWorkflowResult<DailyListSnapshot>.empty();
  bool _loading = true;
  CoreWorkflowResult<DashboardSummary> _summary =
      CoreWorkflowResult<DashboardSummary>.empty();
  String? _targetDate;
  bool _initializedArgs = false;
  final Set<String> _selectedPaperIds = <String>{};
  bool _generating = false;
  ReportFormatOption? _selectedFormat;
  bool _selectionMode = false;
  String _actionMessage = '';
  Timer? _selectionDeadline;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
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

  /// Membatalkan timer ketika pengguna meninggalkan layar.
  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _selectionDeadline?.cancel();
    super.dispose();
  }

  /// Memuat daftar harian dan ringkasan dashboard secara paralel.
  Future<void> _load() async {
    setState(() => _loading = true);
    final target = widget.targetDate ?? _targetDate;
    final results = await Future.wait<Object?>([
      widget.repository.loadToday(targetDate: target),
      widget.repository.loadDashboardSummary(),
    ]);
    final result = results[0] as CoreWorkflowResult<DailyListSnapshot>;
    final summary = results[1] as CoreWorkflowResult<DashboardSummary>;
    if (mounted) {
      _selectionDeadline?.cancel();
      final deadline = result.value?.expiresAt;
      if (deadline != null && deadline.isAfter(DateTime.now().toUtc())) {
        _selectionDeadline = Timer(
          deadline.difference(DateTime.now().toUtc()),
          () {
            if (mounted) setState(() => _selectedPaperIds.clear());
          },
        );
      }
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

  /// Memperbarui data Today ketika pengguna kembali tanpa mengganggu draft pilihan.
  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed &&
        !_loading &&
        !_generating &&
        !_selectionMode) {
      unawaited(_load());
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

  /// Mengonfirmasi bila diminta lalu mengirim generate batch ke Core.
  Future<void> _generateSelected() async {
    final snapshot = _result.value;
    if (snapshot == null ||
        !snapshot.canSelect ||
        _selectedPaperIds.isEmpty ||
        _generating) {
      return;
    }
    if (widget.confirmBeforeGenerate) {
      final count = _selectedPaperIds.length;
      final confirmed = await showAppConfirmDialog(
        context,
        title: 'Generate $count reports?',
        message:
            'Rejected papers will not be offered again. You can undo right after generating.',
        confirmLabel: 'Generate $count reports',
      );
      if (!confirmed || !mounted) return;
    }
    setState(() {
      _generating = true;
      _actionMessage = 'Queuing your selected reports...';
    });
    final result = await widget.repository.generateDailyReports(
      localDate: snapshot.localDate,
      paperIds: _selectedPaperIds.toList(growable: false),
      formatReference: _selectedFormat?.reference,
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
      showBrand: !_selectionMode,
      eyebrow: _selectionMode ? 'Select papers' : formatDateYmd(DateTime.now()),
      title: Text(
        _selectionMode ? 'Today’s offers' : 'Home',
        style: _selectionMode
            ? researchTitleStyle(context, size: 26, height: 1.05)
            : null,
      ),
      onNotificationsRequested: widget.onNotificationsRequested,
      actions: <Widget>[
        if (_selectionMode)
          AppIconButton(
            key: const ValueKey('core-today-close-selection'),
            icon: Icons.close,
            tooltip: 'Back to Home',
            onPressed: () => Navigator.of(context).maybePop(),
          ),
      ],
    ),
    body: _loading ? const _TodaySkeletonBody() : _buildLoadedBody(context),
  );

  /// Memilih format eksplisit tanpa mengubah default akun atau pilihan paper.
  Future<void> _chooseDailyFormat() async {
    if (_generating || widget.formatRepository == null) return;
    await showFormatCatalogDialog(
      context,
      load: widget.formatRepository!.catalog,
      current: _selectedFormat?.reference.identity,
      onCreate: widget.onCreateFormat,
      onSave: (option) async {
        if (mounted) setState(() => _selectedFormat = option);
      },
    );
  }

  Widget _buildLoadedBody(BuildContext context) {
    final showSelectionBar =
        (_selectionMode && _result.value?.canSelect == true) ||
        _selectedPaperIds.isNotEmpty ||
        _actionMessage.isNotEmpty;
    return Column(
      children: <Widget>[
        if (showSelectionBar)
          _TodaySelectionBar(
            selectedCount: _selectedPaperIds.length,
            generating: _generating,
            canGenerate:
                _result.value?.canSelect == true &&
                _selectedPaperIds.isNotEmpty,
            actionMessage: _actionMessage,
            onClear: () => setState(_selectedPaperIds.clear),
            onGenerate: _generateSelected,
          ),
        Expanded(
          child: RefreshIndicator(
            onRefresh: _load,
            child: ListView(
              key: const ValueKey('today-dashboard-scroll-view'),
              physics: const AlwaysScrollableScrollPhysics(),
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
              children: <Widget>[
                if (_selectionMode && widget.formatRepository != null)
                  Card(
                    child: Column(
                      children: [
                        ListTile(
                          title: const Text('Report format'),
                          subtitle: Text(
                            _selectedFormat?.name ?? 'Account default',
                          ),
                          trailing: const Icon(Icons.expand_more),
                          onTap: _generating ? null : _chooseDailyFormat,
                        ),
                        if (_selectedFormat != null)
                          TextButton(
                            onPressed: _generating
                                ? null
                                : () => setState(() => _selectedFormat = null),
                            child: const Text('Use account default'),
                          ),
                      ],
                    ),
                  ),
                if (!_selectionMode) ...[
                  TodayDashboardPanel(
                    result: _summary,
                    onRefresh: _load,
                    showDiscovery: false,
                  ),
                  const SizedBox(height: 32),
                ],
                _buildDailyOffers(context),
                if (!_selectionMode) ...<Widget>[
                  const SizedBox(height: 32),
                  ResearchTaskActions(
                    onExplore: () => openExplore(context),
                    onManual: () =>
                        Navigator.of(context).pushNamed(AppRoutes.manualArxiv),
                  ),
                  const SizedBox(height: 32),
                  if (_summary.isReady && _summary.value != null)
                    ArxivDailySummaryPanel(
                      onRefresh: _load,
                      global: _summary.value!.arxivGlobal,
                      active: _summary.value!.arxivToday,
                    ),
                ],
              ],
            ),
          ),
        ),
      ],
    );
  }

  Widget _buildDailyOffers(BuildContext context) {
    final snapshot = _result.value;
    if (snapshot == null) {
      final isEmpty = _result.state == CoreWorkflowState.empty;
      if (isEmpty) {
        return _TodayEmptyOffers(
          onActivity: () => Navigator.of(context).pushNamed(AppRoutes.pending),
          onExplore: () => openExplore(context),
          onLibrary: () => Navigator.of(context).pushNamed(AppRoutes.library),
        );
      }
      return AppErrorState(
        title: 'Offers unavailable',
        message: _result.message.isEmpty
            ? 'Refresh when a connection is available.'
            : _result.message,
        onRetry: _load,
      );
    }
    final offers = snapshot.papers.take(10).toList(growable: false);
    if (!_selectionMode) {
      return DailyOffersSummaryPanel(
        snapshot: snapshot,
        onOpen: () => Navigator.of(
          context,
        ).pushNamed(AppRoutes.dailyListSelection(snapshot.localDate)),
      );
    }
    return _TodayOffersSection(
      localDate: snapshot.localDate,
      offers: offers,
      canSelect: snapshot.canSelect,
      selectionMessage: snapshot.selectionMessage,
      selectedIds: _selectedPaperIds,
      onToggle: _toggleSelection,
      onReview: widget.onTriageRequested,
    );
  }
}
