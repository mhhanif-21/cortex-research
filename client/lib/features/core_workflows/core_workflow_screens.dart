// Purpose: render the release-only Core workflows without local fake state.
// Boundary: every visual state is derived from a typed Core result; network
// failure never turns into a fabricated successful workflow.

import 'package:flutter/material.dart';

import '../../core/navigation/app_routes.dart';
import '../../core/widgets/status_view.dart';
import '../notifications/notification_deeplink.dart';
import '../notifications/notification_models.dart';
import '../report_pipeline/report_pipeline_models.dart';
import 'core_workflow_repository.dart';

part 'core_workflow_screens_manual_arxiv.dart';
part 'core_workflow_screens_audit.dart';

class CoreTodayWorkflowScreen extends StatefulWidget {
  const CoreTodayWorkflowScreen({
    super.key,
    required this.repository,
    required this.onTriageRequested,
    this.targetDate,
  });

  final CoreWorkflowRepository repository;
  final ValueChanged<String> onTriageRequested;
  final String? targetDate;

  @override
  State<CoreTodayWorkflowScreen> createState() => _CoreTodayWorkflowScreenState();
}

class _CoreTodayWorkflowScreenState extends State<CoreTodayWorkflowScreen> {
  CoreWorkflowResult<List<WorkflowPaper>> _result =
      CoreWorkflowResult<List<WorkflowPaper>>.empty();
  bool _loading = true;
  String? _targetDate;
  bool _initializedArgs = false;

  @override
  void initState() {
    super.initState();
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
    final result = await widget.repository.loadToday(targetDate: target);
    if (mounted) setState(() { _result = result; _loading = false; });
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('Today'),
      actions: <Widget>[
        IconButton(
          key: const ValueKey('core-today-refresh'),
          tooltip: 'Perbarui',
          onPressed: _loading ? null : _load,
          icon: const Icon(Icons.refresh),
        ),
      ],
    ),
    body: _loading
        ? const Center(child: CircularProgressIndicator())
        : _result.state == CoreWorkflowState.empty
            ? Center(
                child: Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 24),
                  child: Column(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      const StatusView(
                        label: 'Today kosong',
                        message: 'Belum ada paper untuk hari ini. Anda dapat memeriksa paper tertunda atau menjelajahi paper baru.',
                        icon: Icons.inbox_outlined,
                      ),
                      const SizedBox(height: 20),
                      FilledButton.icon(
                        onPressed: () => Navigator.of(context).pushNamed(AppRoutes.pending),
                        icon: const Icon(Icons.schedule),
                        label: const Text('Buka Paper Tertunda'),
                      ),
                      const SizedBox(height: 10),
                      OutlinedButton.icon(
                        onPressed: () => Navigator.of(context).pushNamed(AppRoutes.explore),
                        icon: const Icon(Icons.explore_outlined),
                        label: const Text('Jelajahi Paper Terbaru'),
                      ),
                      const SizedBox(height: 10),
                      OutlinedButton.icon(
                        onPressed: () => Navigator.of(context).pushNamed(AppRoutes.library),
                        icon: const Icon(Icons.menu_book_outlined),
                        label: const Text('Pustaka Laporan'),
                      ),
                    ],
                  ),
                ),
              )
            : _CoreResultSurface<List<WorkflowPaper>>(
                result: _result,
                emptyLabel: 'Today kosong',
                emptyMessage: 'Belum ada paper untuk hari ini.',
            builder: (papers) => ListView(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
              physics: const AlwaysScrollableScrollPhysics(),
              children: <Widget>[
                Row(
                  children: [
                    Icon(Icons.auto_stories_outlined, size: 18, color: Theme.of(context).colorScheme.primary),
                    const SizedBox(width: 8),
                    Text(
                      '${papers.length} paper tersedia',
                      key: const ValueKey('core-today-progress'),
                      style: TextStyle(
                        fontSize: 15,
                        fontWeight: FontWeight.w700,
                        color: Theme.of(context).colorScheme.primary,
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                ...papers.map(
                  (paper) => Card(
                    key: ValueKey('core-today-card-${paper.id}'),
                    margin: const EdgeInsets.only(bottom: 12),
                    child: InkWell(
                      borderRadius: BorderRadius.circular(12),
                      onTap: () => widget.onTriageRequested(paper.id),
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              paper.title,
                              style: const TextStyle(
                                fontSize: 16,
                                fontWeight: FontWeight.bold,
                                height: 1.3,
                              ),
                            ),
                            const SizedBox(height: 8),
                            Row(
                              children: [
                                Icon(Icons.people_outline, size: 15, color: Colors.grey.shade600),
                                const SizedBox(width: 6),
                                Expanded(
                                  child: Text(
                                    _paperSubtitle(paper),
                                    style: TextStyle(
                                      fontSize: 13,
                                      color: Colors.grey.shade700,
                                    ),
                                  ),
                                ),
                              ],
                            ),
                            const SizedBox(height: 12),
                            Row(
                              mainAxisAlignment: MainAxisAlignment.end,
                              children: [
                                Text(
                                  'Tinjau Paper',
                                  style: TextStyle(
                                    fontSize: 13,
                                    fontWeight: FontWeight.w600,
                                    color: Theme.of(context).colorScheme.primary,
                                  ),
                                ),
                                const SizedBox(width: 4),
                                Icon(
                                  Icons.chevron_right,
                                  size: 18,
                                  color: Theme.of(context).colorScheme.primary,
                                ),
                              ],
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                ),
              ],
            ),
          ),
  );
}

class CoreTriageWorkflowScreen extends StatefulWidget {
  const CoreTriageWorkflowScreen({
    super.key,
    required this.repository,
    required this.paperId,
    required this.onReportRequested,
  });

  final CoreWorkflowRepository repository;
  final String paperId;
  final ValueChanged<String> onReportRequested;

  @override
  State<CoreTriageWorkflowScreen> createState() => _CoreTriageWorkflowScreenState();
}

class _CoreTriageWorkflowScreenState extends State<CoreTriageWorkflowScreen> {
  final TextEditingController _score = TextEditingController();
  CoreWorkflowResult<WorkflowPaper>? _result;
  String _message = 'Memuat paper...';
  String? _undoToken;
  bool _useProxy = false;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _score.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    final result = await widget.repository.loadPaper(widget.paperId);
    if (mounted) setState(() { _result = result; _message = result.message; });
  }

  Future<void> _submit(String action) async {
    final paper = _result?.value;
    if (paper == null || _busy) return;
    final score = _useProxy ? null : int.tryParse(_score.text.trim());
    if (!_useProxy && (score == null || score < 1 || score > 10)) {
      setState(() => _message = 'Masukkan skor minat 1-10, atau gunakan skor proxy.');
      return;
    }
    setState(() { _busy = true; _message = 'Menyimpan keputusan...'; });
    final result = await widget.repository.submitTriage(
      paper: paper,
      action: action,
      interestScore: score,
      useProxyScore: _useProxy,
    );
    if (!mounted) return;
    setState(() { _busy = false; _undoToken = result.value?.undoToken; _message = _messageFor(result); });
    if (result.isReady && action == 'accept') {
      widget.onReportRequested(paper.id);
    }
  }

  Future<void> _undo() async {
    final token = _undoToken;
    if (token == null || _busy) return;
    setState(() { _busy = true; _message = 'Membatalkan keputusan...'; });
    final result = await widget.repository.undoTriage(
      paperId: widget.paperId,
      undoToken: token,
    );
    if (mounted) {
      setState(() {
        _busy = false;
        _undoToken = result.isReady ? null : token;
        _message = result.isReady ? 'Keputusan dibatalkan.' : _messageFor(result);
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final result = _result;
    if (result == null) return const Scaffold(body: Center(child: CircularProgressIndicator()));
    return Scaffold(
      appBar: AppBar(title: const Text('Tinjauan Paper')),
      body: _CoreResultSurface<WorkflowPaper>(
        result: result,
        emptyLabel: 'Paper tidak ditemukan',
        emptyMessage: 'Paper tidak tersedia di ruang kerja ini.',
        builder: (paper) => ListView(
          padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 16),
          physics: const AlwaysScrollableScrollPhysics(),
          children: <Widget>[
            Text(
              paper.title,
              style: const TextStyle(
                fontSize: 22,
                fontWeight: FontWeight.w800,
                letterSpacing: -0.3,
                height: 1.3,
              ),
            ),
            const SizedBox(height: 8),
            Row(
              children: [
                Icon(Icons.people_outline, size: 16, color: Colors.grey.shade600),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    'Penulis: ${paper.authors.join(', ')}',
                    style: TextStyle(
                      fontSize: 14,
                      color: Colors.grey.shade700,
                      fontWeight: FontWeight.w500,
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 16),
            Card(
              elevation: 0,
              color: Theme.of(context).colorScheme.surfaceContainerHighest.withAlpha(40),
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Icon(Icons.description_outlined, size: 16, color: Theme.of(context).colorScheme.primary),
                        const SizedBox(width: 8),
                        const Text(
                          'Abstrak Makalah',
                          style: TextStyle(fontWeight: FontWeight.bold, fontSize: 14),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                    Text(
                      paper.abstractText,
                      style: const TextStyle(fontSize: 14, height: 1.5),
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 16),
            Card(
              elevation: 0,
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    SwitchListTile(
                      key: const ValueKey('core-triage-proxy-toggle'),
                      contentPadding: EdgeInsets.zero,
                      value: _useProxy,
                      onChanged: _busy ? null : (value) => setState(() => _useProxy = value),
                      title: const Text('Gunakan skor minat proxy otomatis'),
                      subtitle: const Text('Sistem memperkirakan relevansi paper berdasarkan profil riset Anda.'),
                    ),
                    if (!_useProxy) ...[
                      const SizedBox(height: 8),
                      TextField(
                        key: const ValueKey('core-triage-score'),
                        controller: _score,
                        keyboardType: TextInputType.number,
                        decoration: const InputDecoration(
                          labelText: 'Skor minat (1-10)',
                          hintText: 'Masukkan angka 1 sampai 10',
                        ),
                      ),
                    ],
                  ],
                ),
              ),
            ),
            const SizedBox(height: 12),
            Semantics(
              liveRegion: true,
              child: Text(
                _message,
                key: const ValueKey('core-triage-status'),
                style: TextStyle(
                  fontSize: 13,
                  color: Theme.of(context).colorScheme.primary,
                  fontWeight: FontWeight.w500,
                ),
              ),
            ),
            const SizedBox(height: 16),
            Wrap(
              spacing: 10,
              runSpacing: 8,
              children: <Widget>[
                FilledButton.icon(
                  key: const ValueKey('core-triage-accept'),
                  icon: const Icon(Icons.check_circle_outline, size: 18),
                  onPressed: _busy ? null : () => _submit('accept'),
                  label: const Text('Terima'),
                ),
                OutlinedButton.icon(
                  key: const ValueKey('core-triage-defer'),
                  icon: const Icon(Icons.pause_circle_outline, size: 18),
                  onPressed: _busy ? null : () => _submit('defer'),
                  label: const Text('Tunda'),
                ),
                OutlinedButton.icon(
                  key: const ValueKey('core-triage-reject'),
                  icon: const Icon(Icons.close_rounded, size: 18),
                  onPressed: _busy ? null : () => _submit('reject'),
                  label: const Text('Tolak'),
                ),
                if (_undoToken != null)
                  TextButton.icon(
                    key: const ValueKey('core-triage-undo'),
                    icon: const Icon(Icons.undo, size: 18),
                    onPressed: _busy ? null : _undo,
                    label: const Text('Urungkan'),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
