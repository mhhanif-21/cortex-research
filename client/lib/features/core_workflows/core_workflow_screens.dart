// Purpose: render the release-only Core workflows without local fake state.
// Boundary: every visual state is derived from a typed Core result; network
// failure never turns into a fabricated successful workflow.

import 'package:flutter/material.dart';

import '../../core/navigation/app_routes.dart';
import '../../core/widgets/status_view.dart';
import '../notifications/notification_models.dart';
import 'core_workflow_repository.dart';

class CoreTodayWorkflowScreen extends StatefulWidget {
  const CoreTodayWorkflowScreen({
    super.key,
    required this.repository,
    required this.onTriageRequested,
  });

  final CoreWorkflowRepository repository;
  final ValueChanged<String> onTriageRequested;

  @override
  State<CoreTodayWorkflowScreen> createState() => _CoreTodayWorkflowScreenState();
}

class _CoreTodayWorkflowScreenState extends State<CoreTodayWorkflowScreen> {
  CoreWorkflowResult<List<WorkflowPaper>> _result =
      CoreWorkflowResult<List<WorkflowPaper>>.empty();
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    final result = await widget.repository.loadToday();
    if (mounted) setState(() { _result = result; _loading = false; });
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('Today'),
      actions: <Widget>[
        IconButton(
          key: const ValueKey('core-today-refresh'),
          tooltip: 'Refresh',
          onPressed: _loading ? null : _load,
          icon: const Icon(Icons.refresh),
        ),
      ],
    ),
    body: _loading
        ? const Center(child: CircularProgressIndicator())
        : _CoreResultSurface<List<WorkflowPaper>>(
            result: _result,
            emptyLabel: 'Today kosong',
            emptyMessage: 'Belum ada paper untuk hari ini.',
            builder: (papers) => ListView(
              padding: const EdgeInsets.all(16),
              children: <Widget>[
                Text('${papers.length} paper tersedia', key: const ValueKey('core-today-progress')),
                const SizedBox(height: 12),
                ...papers.map(
                  (paper) => Card(
                    key: ValueKey('core-today-card-${paper.id}'),
                    child: ListTile(
                      title: Text(paper.title),
                      subtitle: Text(_paperSubtitle(paper)),
                      trailing: const Icon(Icons.chevron_right),
                      onTap: () => widget.onTriageRequested(paper.id),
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
    setState(() { _busy = true; _message = 'Menyimpan keputusan ke Core...'; });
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
    setState(() { _busy = true; _message = 'Membatalkan keputusan di Core...'; });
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
      appBar: AppBar(title: const Text('Triage')),
      body: _CoreResultSurface<WorkflowPaper>(
        result: result,
        emptyLabel: 'Paper tidak ditemukan',
        emptyMessage: 'Paper tidak tersedia di ruang kerja ini.',
        builder: (paper) => ListView(
          padding: const EdgeInsets.all(16),
          children: <Widget>[
            Text(paper.title, style: const TextStyle(fontSize: 22, fontWeight: FontWeight.bold)),
            const SizedBox(height: 8),
            Text('Penulis: ${paper.authors.join(', ')}'),
            const SizedBox(height: 12),
            Text(paper.abstractText),
            const SizedBox(height: 16),
            SwitchListTile(
              key: const ValueKey('core-triage-proxy-toggle'),
              value: _useProxy,
              onChanged: _busy ? null : (value) => setState(() => _useProxy = value),
              title: const Text('Gunakan skor proxy'),
            ),
            if (!_useProxy)
              TextField(
                key: const ValueKey('core-triage-score'),
                controller: _score,
                keyboardType: TextInputType.number,
                decoration: const InputDecoration(labelText: 'Skor minat (1-10)'),
              ),
            const SizedBox(height: 12),
            Semantics(liveRegion: true, child: Text(_message, key: const ValueKey('core-triage-status'))),
            const SizedBox(height: 12),
            Wrap(
              spacing: 8,
              children: <Widget>[
                FilledButton(
                  key: const ValueKey('core-triage-accept'),
                  onPressed: _busy ? null : () => _submit('accept'),
                  child: const Text('Terima'),
                ),
                OutlinedButton(
                  key: const ValueKey('core-triage-defer'),
                  onPressed: _busy ? null : () => _submit('defer'),
                  child: const Text('Tunda'),
                ),
                OutlinedButton(
                  key: const ValueKey('core-triage-reject'),
                  onPressed: _busy ? null : () => _submit('reject'),
                  child: const Text('Tolak'),
                ),
                if (_undoToken != null)
                  TextButton(
                    key: const ValueKey('core-triage-undo'),
                    onPressed: _busy ? null : _undo,
                    child: const Text('Undo'),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class ManualArxivScreen extends StatefulWidget {
  const ManualArxivScreen({super.key, required this.repository});

  final CoreWorkflowRepository repository;

  @override
  State<ManualArxivScreen> createState() => _ManualArxivScreenState();
}

class _ManualArxivScreenState extends State<ManualArxivScreen> {
  final TextEditingController _input = TextEditingController();
  bool _busy = false;
  bool _needsConfirmation = false;
  String _message = '';

  @override
  void dispose() { _input.dispose(); super.dispose(); }

  Future<void> _submit({required bool confirmed}) async {
    setState(() { _busy = true; _message = 'Mengirim Arxiv ke Core...'; });
    final result = await widget.repository.submitManualArxiv(
      input: _input.text,
      withdrawnConfirmation: confirmed,
    );
    if (!mounted) return;
    if (result.state == CoreWorkflowState.conflict && !confirmed) {
      setState(() { _busy = false; _needsConfirmation = true; _message = 'Paper ditarik; konfirmasi diperlukan untuk melanjutkan.'; });
      return;
    }
    setState(() { _busy = false; _message = _messageFor(result); });
    final outcome = result.value;
    if (!result.isReady || outcome == null) return;
    if (outcome.outcome == 'redirect' && outcome.reportId != null) {
      Navigator.of(context).pushReplacementNamed(AppRoutes.report(outcome.reportId!));
    } else if (outcome.outcome == 'queued' && outcome.paperId != null) {
      Navigator.of(context).pushReplacementNamed(
        AppRoutes.reportGenerate(outcome.paperId!),
        arguments: outcome.jobId,
      );
    } else if (outcome.outcome == 'deferred') {
      Navigator.of(context).pushReplacementNamed(AppRoutes.pending);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Tambah Arxiv')),
    body: ListView(
      padding: const EdgeInsets.all(16),
      children: <Widget>[
        TextField(
          key: const ValueKey('manual-arxiv-input'),
          controller: _input,
          enabled: !_busy,
          decoration: const InputDecoration(
            labelText: 'Arxiv ID atau URL',
            hintText: '2401.12345 atau https://arxiv.org/abs/2401.12345',
          ),
        ),
        const SizedBox(height: 12),
        if (_message.isNotEmpty) Semantics(liveRegion: true, child: Text(_message)),
        const SizedBox(height: 12),
        FilledButton(
          key: const ValueKey('manual-arxiv-submit'),
          onPressed: _busy ? null : () => _submit(confirmed: false),
          child: const Text('Generate report'),
        ),
        if (_needsConfirmation)
          FilledButton.tonal(
            key: const ValueKey('manual-arxiv-confirm-withdrawn'),
            onPressed: _busy ? null : () => _submit(confirmed: true),
            child: const Text('Tetap lanjutkan'),
          ),
      ],
    ),
  );
}

class CoreAuditScreen extends StatefulWidget {
  const CoreAuditScreen({super.key, required this.repository});

  final CoreWorkflowRepository repository;

  @override
  State<CoreAuditScreen> createState() => _CoreAuditScreenState();
}

class _CoreAuditScreenState extends State<CoreAuditScreen> {
  CoreWorkflowResult<List<AuditRecord>>? _audit;
  CoreWorkflowResult<List<WorkflowPaper>>? _rejected;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    final results = await Future.wait<Object>([
      widget.repository.loadAudit(),
      widget.repository.loadRecentRejected(),
    ]);
    if (mounted) setState(() {
      _audit = results[0] as CoreWorkflowResult<List<AuditRecord>>;
      _rejected = results[1] as CoreWorkflowResult<List<WorkflowPaper>>;
    });
  }

  @override
  Widget build(BuildContext context) {
    if (_audit == null || _rejected == null) {
      return const Scaffold(body: Center(child: CircularProgressIndicator()));
    }
    return Scaffold(
      appBar: AppBar(title: const Text('Audit')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: <Widget>[
          const Text('Riwayat triase 30 hari', style: TextStyle(fontWeight: FontWeight.bold)),
          _CoreResultSurface<List<AuditRecord>>(
            result: _audit!,
            emptyLabel: 'Audit kosong',
            emptyMessage: 'Belum ada keputusan triase dalam 30 hari.',
            builder: (records) => Column(
              children: records.map((record) => ListTile(
                title: Text(record.eventType),
                subtitle: Text(record.createdAt.toIso8601String()),
              )).toList(growable: false),
            ),
          ),
          const SizedBox(height: 16),
          const Text('Paper ditolak terbaru', style: TextStyle(fontWeight: FontWeight.bold)),
          _CoreResultSurface<List<WorkflowPaper>>(
            result: _rejected!,
            emptyLabel: 'Tidak ada penolakan terbaru',
            emptyMessage: 'Tidak ada paper ditolak dalam tujuh hari terakhir.',
            builder: (papers) => Column(
              children: papers.map((paper) => ListTile(title: Text(paper.title))).toList(growable: false),
            ),
          ),
        ],
      ),
    );
  }
}

class CoreNotificationWorkflowScreen extends StatefulWidget {
  const CoreNotificationWorkflowScreen({
    super.key,
    required this.repository,
    required this.session,
  });

  final CoreWorkflowRepository repository;
  final SessionState session;

  @override
  State<CoreNotificationWorkflowScreen> createState() => _CoreNotificationWorkflowScreenState();
}

class _CoreNotificationWorkflowScreenState extends State<CoreNotificationWorkflowScreen> {
  CoreWorkflowResult<List<NotificationEvent>>? _result;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    final result = await widget.repository.loadNotifications();
    if (mounted) setState(() => _result = result);
  }

  Future<void> _open(NotificationEvent event) async {
    await widget.repository.markNotificationRead(event.notificationId);
    if (!mounted) return;
    final decision = RouteGuard().resolve(event.deepLink, widget.session);
    Navigator.of(context).pushNamed(
      decision.kind == RouteDecisionKind.allow ? decision.path : '/not-found',
    );
  }

  @override
  Widget build(BuildContext context) {
    final result = _result;
    if (result == null) return const Scaffold(body: Center(child: CircularProgressIndicator()));
    return Scaffold(
      appBar: AppBar(title: const Text('Notifications')),
      body: _CoreResultSurface<List<NotificationEvent>>(
        result: result,
        emptyLabel: 'Inbox kosong',
        emptyMessage: 'Belum ada notifikasi.',
        builder: (notifications) => ListView(
          children: notifications.map((event) => ListTile(
            key: ValueKey('core-notification-${event.notificationId}'),
            title: Text(event.title),
            subtitle: Text(event.body),
            leading: Icon(event.isRead ? Icons.notifications_none : Icons.notifications_active),
            onTap: () => _open(event),
          )).toList(growable: false),
        ),
      ),
    );
  }
}

class _CoreResultSurface<T> extends StatelessWidget {
  const _CoreResultSurface({
    required this.result,
    required this.emptyLabel,
    required this.emptyMessage,
    required this.builder,
  });

  final CoreWorkflowResult<T> result;
  final String emptyLabel;
  final String emptyMessage;
  final Widget Function(T value) builder;

  @override
  Widget build(BuildContext context) {
    if (result.isReady && result.value != null) return builder(result.value as T);
    if (result.state == CoreWorkflowState.empty) {
      return StatusView(label: emptyLabel, message: emptyMessage, icon: Icons.inbox_outlined);
    }
    return StatusView(
      label: _label(result.state),
      message: result.message.isEmpty ? 'Coba lagi setelah koneksi tersedia.' : result.message,
      icon: result.state == CoreWorkflowState.unauthorized ? Icons.lock_outline : Icons.cloud_off_outlined,
    );
  }

  String _label(CoreWorkflowState state) => switch (state) {
    CoreWorkflowState.unauthorized => 'Sesi diperlukan',
    CoreWorkflowState.validation => 'Input tidak valid',
    CoreWorkflowState.conflict => 'Perubahan memerlukan konfirmasi',
    CoreWorkflowState.offline => 'Core tidak tersedia',
    CoreWorkflowState.failure => 'Workflow gagal',
    CoreWorkflowState.ready || CoreWorkflowState.empty => '',
  };
}

String _paperSubtitle(WorkflowPaper paper) {
  final authors = paper.authors.isEmpty ? '' : paper.authors.join(', ');
  return authors.isEmpty ? paper.status : '$authors · ${paper.status}';
}

String _messageFor<T>(CoreWorkflowResult<T> result) {
  if (result.isReady) return 'Perubahan tersimpan di Core.';
  return result.message.isEmpty ? 'Permintaan belum dapat diselesaikan.' : result.message;
}
