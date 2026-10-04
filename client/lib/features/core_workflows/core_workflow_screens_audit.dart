// Part of core_workflow_screens: layar audit, notifikasi, dan helper hasil Core.

part of 'core_workflow_screens.dart';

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

  String _humanizeEventType(String type) => switch(type) {
    'triage_accepted' => 'Diterima',
    'triage_rejected' => 'Ditolak',
    'triage_deferred' => 'Ditunda',
    'manual_arxiv_submitted' => 'Pengajuan Manual',
    'report_complete' => 'Laporan Selesai',
    'report_failed' => 'Laporan Gagal',
    'auto_generation' => 'Generasi Otomatis',
    _ => type.replaceAll('_', ' ').split(' ').map((w) => w.isNotEmpty ? '${w[0].toUpperCase()}${w.substring(1)}' : '').join(' '),
  };

  String _formatAuditTimestamp(DateTime dt) {
    const months = ['Jan','Feb','Mar','Apr','Mei','Jun','Jul','Agt','Sep','Okt','Nov','Des'];
    return '${dt.day} ${months[dt.month-1]} ${dt.year}, ${dt.hour.toString().padLeft(2,'0')}:${dt.minute.toString().padLeft(2,'0')} WIB';
  }

  @override
  Widget build(BuildContext context) {
    if (_audit == null || _rejected == null) {
      return const Scaffold(body: Center(child: CircularProgressIndicator()));
    }
    return Scaffold(
      appBar: AppBar(title: const Text('Riwayat Aktivitas')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: <Widget>[
          const Text('Riwayat triase 30 hari', style: TextStyle(fontWeight: FontWeight.bold)),
          _CoreResultSurface<List<AuditRecord>>(
            result: _audit!,
            emptyLabel: 'Audit kosong',
            emptyMessage: 'Belum ada keputusan triase dalam 30 hari.',
            builder: (records) => Column(
              children: records.map((record) => Card(
                child: ListTile(
                  title: Text(_humanizeEventType(record.eventType)),
                  subtitle: Text(_formatAuditTimestamp(record.createdAt)),
                ),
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
    // Use the same NotificationDeepLinkAuthorizer as NotificationScreen so that
    // routing behaviour is identical in production and non-production runtimes.
    // This fixes Bug #2: old daily_list_ready notifications no longer route to
    // /today — they always open the correct dated DailyListHistoryScreen.
    final decision = NotificationDeepLinkAuthorizer().authorize(
      event.deepLink,
      widget.session,
    );
    if (!decision.isAllowed || decision.routeName == null) {
      Navigator.of(context).pushNamed('/not-found');
      return;
    }
    Navigator.of(context).pushNamed(
      decision.routeName!,
      arguments: decision.resourceId,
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
    CoreWorkflowState.offline => 'Layanan tidak tersedia',
    CoreWorkflowState.failure => 'Workflow gagal',
    CoreWorkflowState.ready || CoreWorkflowState.empty => '',
  };
}

String _humanizeStatus(String status) {
  return switch (status.toLowerCase()) {
    'offered' || 'discovered' || 'pending_triage' => 'Siap Ditinjau',
    'accepted' => 'Diterima',
    'deferred' => 'Ditunda',
    'rejected' => 'Ditolak',
    'completed' => 'Laporan Siap',
    _ => status,
  };
}

String _paperSubtitle(WorkflowPaper paper) {
  final authors = paper.authors.isEmpty ? 'Penulis tidak tertera' : paper.authors.join(', ');
  final statusLabel = _humanizeStatus(paper.status);
  return '$authors · $statusLabel';
}

String _messageFor<T>(CoreWorkflowResult<T> result) {
  if (result.isReady) return 'Perubahan berhasil disimpan.';
  return result.message.isEmpty ? 'Permintaan belum dapat diselesaikan.' : result.message;
}
