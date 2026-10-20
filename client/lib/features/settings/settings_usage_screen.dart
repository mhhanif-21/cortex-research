// Menyediakan layar Usage mandiri agar rute Settings dapat menyambungnya.
// Layar memakai UsageSummaryPort dan tidak mengarang angka usage.

import 'package:flutter/material.dart';

import 'settings_ports.dart';
import 'settings_usage_view.dart';
import 'settings_widgets.dart';

/// Layar ringkasan usage dan batas akun.
class SettingsUsageScreen extends StatelessWidget {
  /// Membuat layar usage dengan port ringkasan dan aksi umpan balik.
  const SettingsUsageScreen({
    super.key,
    required this.port,
    this.onSendFeedback,
  });

  final UsageSummaryPort port;
  final VoidCallback? onSendFeedback;

  @override
  Widget build(BuildContext context) {
    return SettingsSubScaffold(
      title: 'Usage and limits',
      subtitle: 'Your limits and what you have used',
      child: SettingsUsageView(port: port, onSendFeedback: onSendFeedback),
    );
  }
}
