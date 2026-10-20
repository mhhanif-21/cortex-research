// Menampilkan ringkasan usage dan batas akun sesuai board Usage.
// Angka berasal dari UsageSummaryPort; state belum tersedia ditampilkan jujur.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_state_views.dart';
import '../../core/ui/app_overlays.dart';
import 'settings_ports.dart';
import 'settings_widgets.dart';

/// Menampilkan ringkasan usage akun beserta batas laporan dan pengaturan.
class SettingsUsageView extends StatefulWidget {
  /// Membuat tampilan usage dengan port ringkasan dan aksi umpan balik.
  const SettingsUsageView({
    super.key,
    required this.port,
    this.onSendFeedback,
    this.scrollable = true,
  });

  final UsageSummaryPort port;
  final VoidCallback? onSendFeedback;

  /// Menentukan apakah tampilan menyediakan gulirnya sendiri.
  final bool scrollable;

  @override
  State<SettingsUsageView> createState() => _SettingsUsageViewState();
}

class _SettingsUsageViewState extends State<SettingsUsageView> {
  UsageSummarySnapshot? _snapshot;
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void didUpdateWidget(covariant SettingsUsageView oldWidget) {
    super.didUpdateWidget(oldWidget);
    // Memuat ulang saat port berganti agar state tidak menampilkan data lama.
    if (!identical(oldWidget.port, widget.port)) _load();
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    final snapshot = await widget.port.load();
    if (!mounted) return;
    setState(() {
      _snapshot = snapshot;
      _loading = false;
    });
  }

  @override
  Widget build(BuildContext context) {
    if (_loading) {
      return const Padding(
        padding: EdgeInsets.all(24),
        child: AppSkeletonList(rows: 3),
      );
    }
    final tokens = context.appThemeTokens;
    final snapshot = _snapshot;
    if (snapshot == null ||
        snapshot.state == UsageSummaryState.unavailable ||
        snapshot.summary == null) {
      return _wrapContent(<Widget>[
        AppStatusBanner(
          key: const ValueKey('settings-usage-unavailable'),
          message: snapshot?.message ?? 'Usage data is not available yet.',
        ),
      ]);
    }
    final summary = snapshot.summary!;
    final limitReached = summary.isReportLimitReached;
    return _wrapContent(<Widget>[
      const SettingsSectionLabel(label: 'Today'),
      _UsageMetric(
        label: 'Reports generated',
        value: summary.reportsGenerated,
        max: summary.reportLimit,
        progress: summary.reportProgress,
        tone: limitReached ? AppStatusTone.error : AppStatusTone.success,
        footer: limitReached
            ? 'Limit reached. Resets in ${summary.resetWindowLabel}.'
            : '${summary.reportsRemaining} left today. Resets in ${summary.resetWindowLabel}.',
        footerKey: limitReached ? const ValueKey('settings-usage-limit') : null,
      ),
      const SettingsSectionLabel(label: 'Your setup'),
      _UsageMetric(
        label: 'Active subcategories',
        value: summary.activeSubcategories,
        max: summary.maxSubcategories,
        progress: summary.maxSubcategories <= 0
            ? 0
            : summary.activeSubcategories / summary.maxSubcategories,
        tone: AppStatusTone.info,
        footer: 'Change them in Settings, Categories.',
      ),
      _UsageMetric(
        label: 'Custom formats',
        value: summary.customFormats,
        max: summary.maxFormats,
        progress: summary.maxFormats <= 0
            ? 0
            : summary.customFormats / summary.maxFormats,
        tone: AppStatusTone.info,
        footer: 'Manage them in Settings, My formats.',
      ),
      const SizedBox(height: 20),
      Text(
        'Limits keep reports fast for everyone. Need more?',
        style: TextStyle(fontSize: 13, height: 1.5, color: tokens.inkSoft),
      ),
      const SizedBox(height: 8),
      SettingsRow(title: 'Send feedback', onTap: widget.onSendFeedback),
    ]);
  }

  /// Membungkus konten sesuai kebutuhan gulir dari tempat pemanggilnya.
  Widget _wrapContent(List<Widget> children) {
    if (!widget.scrollable) {
      return Padding(
        padding: const EdgeInsets.fromLTRB(20, 8, 20, 24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: children,
        ),
      );
    }
    return ListView(
      key: const ValueKey('settings-usage-scroll'),
      padding: const EdgeInsets.fromLTRB(20, 8, 20, 24),
      children: children,
    );
  }
}

class _UsageMetric extends StatelessWidget {
  const _UsageMetric({
    required this.label,
    required this.value,
    required this.max,
    required this.progress,
    required this.tone,
    required this.footer,
    this.footerKey,
  });

  final String label;
  final int value;
  final int max;
  final double progress;
  final AppStatusTone tone;
  final String footer;
  final Key? footerKey;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final (background, foreground) = switch (tone) {
      AppStatusTone.error => (tokens.terracotta, tokens.terracottaText),
      AppStatusTone.success => (tokens.sage, tokens.sageText),
      AppStatusTone.info => (tokens.copper, tokens.inkSoft),
    };
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 14),
      decoration: BoxDecoration(
        border: Border(top: BorderSide(color: tokens.borderSoft)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Row(
            crossAxisAlignment: CrossAxisAlignment.baseline,
            textBaseline: TextBaseline.alphabetic,
            children: <Widget>[
              Expanded(
                child: Text(
                  label,
                  style: TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w600,
                    color: tokens.ink,
                  ),
                ),
              ),
              Text(
                '$value',
                style: TextStyle(
                  fontSize: 20,
                  fontWeight: FontWeight.w700,
                  color: foreground,
                ),
              ),
              Text(
                ' / $max',
                style: TextStyle(fontSize: 14, color: tokens.inkSoft),
              ),
            ],
          ),
          const SizedBox(height: 10),
          ClipRRect(
            borderRadius: BorderRadius.circular(3),
            child: LinearProgressIndicator(
              value: progress.clamp(0.0, 1.0),
              minHeight: 6,
              backgroundColor: tokens.surface2,
              valueColor: AlwaysStoppedAnimation<Color>(background),
            ),
          ),
          const SizedBox(height: 8),
          Text(
            footer,
            key: footerKey,
            style: TextStyle(fontSize: 12, color: foreground),
          ),
        ],
      ),
    );
  }
}

/// Membuka ringkasan usage dalam sheet agar dapat dipakai dari layar Settings.
Future<void> showSettingsUsageSheet(
  BuildContext context, {
  required UsageSummaryPort port,
  VoidCallback? onSendFeedback,
}) {
  return showAppSheet<void>(
    context,
    title: 'Usage and limits',
    builder: (sheetContext) => SettingsUsageView(
      port: port,
      onSendFeedback: onSendFeedback,
      scrollable: false,
    ),
  );
}
