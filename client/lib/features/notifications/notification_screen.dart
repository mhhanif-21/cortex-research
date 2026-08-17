// Purpose: render the persisted inbox and expose safe notification navigation.

import 'package:flutter/material.dart';

import '../../core/navigation/app_routes.dart';
import '../../core/widgets/status_view.dart';
import 'notification_models.dart';
import 'notification_view_model.dart';

class NotificationScreen extends StatefulWidget {
  const NotificationScreen({
    super.key,
    required this.viewModel,
    required this.session,
  });

  final NotificationViewModel viewModel;
  final SessionState session;

  @override
  State<NotificationScreen> createState() => _NotificationScreenState();
}

class _NotificationScreenState extends State<NotificationScreen> {
  @override
  void initState() {
    super.initState();
    widget.viewModel.addListener(_refresh);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) widget.viewModel.load();
    });
  }

  @override
  void dispose() {
    widget.viewModel.removeListener(_refresh);
    super.dispose();
  }

  void _refresh() {
    if (mounted) setState(() {});
  }

  void _open(NotificationEvent event) {
    final decision = widget.viewModel.handler.authorize(
      event,
      widget.session,
    );
    widget.viewModel.markRead(event.notificationId);
    if (!decision.isAllowed || decision.routeName == null) {
      Navigator.of(context).pushNamed('/not-found');
      return;
    }
    Navigator.of(context).pushNamed(decision.routeName!);
  }

  @override
  Widget build(BuildContext context) {
    final state = widget.viewModel.state;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Notifications'),
        actions: [
          Semantics(
            label: '${state.unreadCount} notifications unread',
            liveRegion: true,
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16),
              child: Center(child: Text('${state.unreadCount}')),
            ),
          ),
        ],
      ),
      body: state.isLoading
          ? const Center(child: CircularProgressIndicator())
          : state.notifications.isEmpty
              ? StatusView(
                  label: 'Inbox kosong',
                  message: state.message,
                  icon: Icons.notifications_none,
                )
              : ListView.builder(
                  itemCount: state.notifications.length,
                  itemBuilder: (context, index) {
                    final event = state.notifications[index];
                    return _NotificationTile(
                      event: event,
                      onTap: () => _open(event),
                    );
                  },
                ),
    );
  }
}

class _NotificationTile extends StatelessWidget {
  const _NotificationTile({required this.event, required this.onTap});

  final NotificationEvent event;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final stateLabel = event.isRead ? 'read' : 'unread';
    return Semantics(
      button: true,
      label: '${event.title}. $stateLabel notification.',
      hint: 'Open notification',
      child: ListTile(
        key: ValueKey('notification-${event.notificationId}'),
        leading: Icon(
          event.isRead
              ? Icons.notifications_none
              : Icons.notifications_active,
        ),
        title: Text(event.title),
        subtitle: Text(event.body),
        trailing: event.pushFailed
            ? const Tooltip(
                message: 'Push gagal; tersedia di inbox',
                child: Icon(Icons.cloud_off),
              )
            : null,
        onTap: onTap,
      ),
    );
  }
}
