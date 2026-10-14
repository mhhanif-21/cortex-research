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
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final results = await Future.wait<Object>([
      widget.repository.loadAudit(),
      widget.repository.loadRecentRejected(),
    ]);
    if (mounted) {
      setState(() {
        _audit = results[0] as CoreWorkflowResult<List<AuditRecord>>;
        _rejected = results[1] as CoreWorkflowResult<List<WorkflowPaper>>;
      });
    }
  }

  String _humanizeEventType(String type) => switch (type) {
    'triage_accepted' => 'Accepted',
    'triage_rejected' => 'Rejected',
    'triage_deferred' => 'Deferred',
    'manual_arxiv_submitted' => 'Manual Submission',
    'report_complete' => 'Report Complete',
    'report_failed' => 'Report Failed',
    'auto_generation' => 'Auto Generation',
    _ =>
      type
          .replaceAll('_', ' ')
          .split(' ')
          .map(
            (w) => w.isNotEmpty ? '${w[0].toUpperCase()}${w.substring(1)}' : '',
          )
          .join(' '),
  };

  @override
  Widget build(BuildContext context) {
    if (_audit == null || _rejected == null) {
      return const Scaffold(body: Center(child: CircularProgressIndicator()));
    }
    return Scaffold(
      appBar: AppBar(title: const Text('Activity history')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: <Widget>[
          const Text(
            'Triage history · 30 days',
            style: TextStyle(fontWeight: FontWeight.bold),
          ),
          _CoreResultSurface<List<AuditRecord>>(
            result: _audit!,
            emptyLabel: 'No activity yet',
            emptyMessage:
                'There are no triage decisions from the last 30 days.',
            builder: (records) => Column(
              children: records
                  .map(
                    (record) => Card(
                      child: ListTile(
                        title: Text(_humanizeEventType(record.eventType)),
                        subtitle: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            Text(formatAuditTimestamp(record.createdAt)),
                            if (record.reason != null &&
                                record.reason!.trim().isNotEmpty)
                              Padding(
                                padding: const EdgeInsets.only(top: 4),
                                child: Text(
                                  'Reason: ${record.reason!.trim()}',
                                  key: ValueKey('audit-reason-${record.id}'),
                                ),
                              ),
                          ],
                        ),
                      ),
                    ),
                  )
                  .toList(growable: false),
            ),
          ),
          const SizedBox(height: 16),
          const Text(
            'Recently rejected papers',
            style: TextStyle(fontWeight: FontWeight.bold),
          ),
          _CoreResultSurface<List<WorkflowPaper>>(
            result: _rejected!,
            emptyLabel: 'No recent rejections',
            emptyMessage:
                'There are no rejected papers from the last seven days.',
            builder: (papers) => Column(
              children: papers
                  .map((paper) => ListTile(title: Text(paper.title)))
                  .toList(growable: false),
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
  State<CoreNotificationWorkflowScreen> createState() =>
      _CoreNotificationWorkflowScreenState();
}

class _CoreNotificationWorkflowScreenState
    extends State<CoreNotificationWorkflowScreen> {
  CoreWorkflowResult<List<NotificationEvent>>? _result;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final result = await widget.repository.loadNotifications();
    if (mounted) setState(() => _result = result);
  }

  Future<void> _open(NotificationEvent event) async {
    final markResult = await widget.repository.markNotificationRead(
      event.notificationId,
    );
    if (!mounted) return;
    if (markResult.isReady && _result?.value != null) {
      final current = _result!.value!;
      setState(() {
        _result = CoreWorkflowResult.ready(
          current
              .map(
                (item) => item.notificationId == event.notificationId
                    ? item.copyWith(isRead: true)
                    : item,
              )
              .toList(growable: false),
        );
      });
    }
    // Kegagalan menandai dibaca tetap dilaporkan, bukan diabaikan diam-diam.
    if (!markResult.isReady) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            markResult.message.isEmpty
                ? 'Could not mark notification as read.'
                : markResult.message,
          ),
        ),
      );
    }
    // Routing umur 24 jam: daftar harian segar menuju halaman pemilihan paper,
    // yang kedaluwarsa menuju riwayat tanggal; deep link lain tetap kanonik.
    final decision = NotificationDeepLinkAuthorizer().authorizeEvent(
      event,
      widget.session,
    );
    if (!decision.isAllowed || decision.routeName == null) {
      Navigator.of(context).pushNamed('/not-found');
      return;
    }
    Navigator.of(
      context,
    ).pushNamed(decision.routeName!, arguments: decision.resourceId);
  }

  IconData _eventIcon(NotificationEvent event) {
    return switch (event.eventType) {
      NotificationEventType.reportComplete => Icons.task_alt,
      NotificationEventType.reportFailed => Icons.error_outline,
      NotificationEventType.inactivityPapersSelected => Icons.auto_awesome,
      NotificationEventType.exportReady => Icons.download_done,
      NotificationEventType.accessRevoked => Icons.lock_outline,
      _ => event.isRead ? Icons.notifications_none : Icons.notifications_active,
    };
  }

  Widget _eventSubtitle(BuildContext context, NotificationEvent event) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(event.body),
        if (event.paperTitles.isNotEmpty) ...<Widget>[
          const SizedBox(height: 4),
          ...event.paperTitles.map(
            (title) => Text(
              title,
              style: TextStyle(
                fontSize: 12,
                color: Theme.of(context).colorScheme.onSurfaceVariant,
              ),
            ),
          ),
        ],
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final result = _result;
    if (result == null) {
      return const Scaffold(body: Center(child: CircularProgressIndicator()));
    }
    return Scaffold(
      appBar: AppBar(title: const Text('Notifications')),
      body: RefreshIndicator(
        onRefresh: _load,
        child: _buildNotificationList(result),
      ),
    );
  }

  Widget _buildNotificationList(
    CoreWorkflowResult<List<NotificationEvent>> result,
  ) {
    if (result.state == CoreWorkflowState.empty) {
      return ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        children: const <Widget>[
          SizedBox(height: 140),
          StatusView(
            label: 'You’re all caught up',
            message: 'New notifications will appear here.',
            icon: Icons.notifications_none,
          ),
        ],
      );
    }
    if (!result.isReady || result.value == null) {
      return ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        children: <Widget>[
          const SizedBox(height: 140),
          StatusView(
            label: 'Notifications unavailable',
            message: result.message.isEmpty
                ? 'Refresh when a connection is available.'
                : result.message,
            icon: Icons.cloud_off_outlined,
          ),
          Center(
            child: TextButton.icon(
              onPressed: _load,
              icon: const Icon(Icons.refresh),
              label: const Text('Try again'),
            ),
          ),
        ],
      );
    }
    final notifications = result.value!;
    final unreadCount = notifications.where((event) => !event.isRead).length;
    return ListView(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 24),
      children: <Widget>[
        Padding(
          padding: const EdgeInsets.only(bottom: 12),
          child: Text(
            unreadCount == 0
                ? 'All notifications read'
                : '$unreadCount unread notification${unreadCount == 1 ? '' : 's'}',
            key: const ValueKey('notification-inbox-summary'),
            style: Theme.of(context).textTheme.titleSmall,
          ),
        ),
        ...notifications.map(_buildNotificationCard),
      ],
    );
  }

  Widget _buildNotificationCard(NotificationEvent event) {
    final theme = Theme.of(context);
    return Card(
      key: ValueKey('core-notification-${event.notificationId}'),
      color: event.isRead ? null : theme.colorScheme.primaryContainer,
      margin: const EdgeInsets.only(bottom: 10),
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: () => _open(event),
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Padding(
                padding: const EdgeInsets.only(top: 2, right: 12),
                child: Icon(_eventIcon(event)),
              ),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Row(
                      children: <Widget>[
                        Expanded(
                          child: Text(
                            event.title,
                            style: TextStyle(
                              fontWeight: event.isRead
                                  ? FontWeight.w500
                                  : FontWeight.w700,
                            ),
                          ),
                        ),
                        Text(
                          event.isRead ? 'Read' : 'Unread',
                          key: ValueKey(
                            'notification-read-state-${event.notificationId}',
                          ),
                          style: theme.textTheme.labelSmall,
                        ),
                      ],
                    ),
                    const SizedBox(height: 5),
                    _eventSubtitle(context, event),
                    const SizedBox(height: 8),
                    Text(
                      formatAuditTimestamp(event.createdAt),
                      style: theme.textTheme.labelSmall?.copyWith(
                        color: Theme.of(context).colorScheme.onSurfaceVariant,
                      ),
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
    if (result.isReady && result.value != null) {
      return builder(result.value as T);
    }
    if (result.state == CoreWorkflowState.empty) {
      return StatusView(
        label: emptyLabel,
        message: emptyMessage,
        icon: Icons.inbox_outlined,
      );
    }
    return StatusView(
      label: _label(result.state),
      message: result.message.isEmpty
          ? 'Coba lagi setelah koneksi tersedia.'
          : result.message,
      icon: result.state == CoreWorkflowState.unauthorized
          ? Icons.lock_outline
          : Icons.cloud_off_outlined,
    );
  }

  String _label(CoreWorkflowState state) => switch (state) {
    CoreWorkflowState.unauthorized => 'Sign-in required',
    CoreWorkflowState.validation => 'Invalid input',
    CoreWorkflowState.conflict => 'Confirmation required',
    CoreWorkflowState.offline => 'Service unavailable',
    CoreWorkflowState.failure => 'Request failed',
    CoreWorkflowState.ready || CoreWorkflowState.empty => '',
  };
}

String _paperSubtitle(WorkflowPaper paper) {
  final authors = paper.authors.isEmpty
      ? 'Authors unavailable'
      : paper.authors.join(', ');
  final statusLabel = workflowPaperStatusLabel(paper.status);
  return '$authors · $statusLabel';
}

String _messageFor<T>(CoreWorkflowResult<T> result) {
  if (result.isReady) return 'Changes saved.';
  return result.message.isEmpty
      ? 'The request could not be completed.'
      : result.message;
}
