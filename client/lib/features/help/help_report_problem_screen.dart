// Menampilkan laporan masalah dan konfirmasi terkirim memakai FeedbackPort.
// Konteks laporan hanya dikirim bila tersedia nyata dan dipilih pengguna.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_fields.dart';
import '../../core/ui/app_state_views.dart';
import 'feedback_port.dart';
import 'help_content.dart';
import 'help_scaffold.dart';
import 'help_sent_view.dart';

/// Layar report a problem dengan pilihan alasan dan konteks laporan opsional.
class ReportProblemScreen extends StatefulWidget {
  /// Membuat layar laporan dengan port kiriman, konteks, dan callback hasil.
  const ReportProblemScreen({
    super.key,
    this.port = const UnavailableFeedbackPort(),
    this.contextLabel,
    this.onDone,
    this.onBackToHelp,
    this.onBack,
  });

  final FeedbackPort port;
  final String? contextLabel;
  final VoidCallback? onDone;
  final VoidCallback? onBackToHelp;
  final VoidCallback? onBack;

  @override
  State<ReportProblemScreen> createState() => _ReportProblemScreenState();
}

class _ReportProblemScreenState extends State<ReportProblemScreen> {
  final TextEditingController _details = TextEditingController();
  int _reasonIndex = 0;
  bool _includeReport = true;
  FeedbackResult? _result;
  bool _submitting = false;

  @override
  void dispose() {
    _details.dispose();
    super.dispose();
  }

  /// Mengirim laporan masalah dengan alasan wajib dan konteks yang nyata.
  Future<void> _submit() async {
    final reason = HelpContent.reportProblemReasons[_reasonIndex];
    final details = _details.text.trim();
    setState(() {
      _submitting = true;
      _result = null;
    });
    final result = await widget.port.submit(
      FeedbackSubmission(
        kind: FeedbackKind.reportProblem,
        message: details.isEmpty ? reason : '$reason\n\n$details',
        contextLabel: _includeReport ? widget.contextLabel : null,
      ),
    );
    if (!mounted) return;
    setState(() {
      _submitting = false;
      _result = result;
    });
  }

  @override
  Widget build(BuildContext context) {
    if (_result?.isSent ?? false) {
      return HelpSentView(
        title: HelpContent.reportProblemSentTitle,
        message: HelpContent.reportProblemSentBody,
        primaryLabel: 'Done',
        onPrimary: widget.onDone,
      );
    }
    final sent = _result != null && !_result!.isSent;
    final tokens = context.appThemeTokens;
    return HelpScaffold(
      title: HelpContent.reportProblemTitle,
      subtitle: HelpContent.reportProblemSubtitle,
      onBack: widget.onBack,
      child: ListView(
        padding: const EdgeInsets.fromLTRB(20, 10, 20, 24),
        children: <Widget>[
          for (
            var index = 0;
            index < HelpContent.reportProblemReasons.length;
            index++
          )
            _ReasonOption(
              label: HelpContent.reportProblemReasons[index],
              selected: _reasonIndex == index,
              onTap: () => setState(() => _reasonIndex = index),
            ),
          const SizedBox(height: 12),
          Text(
            'Details (optional)',
            style: TextStyle(
              fontSize: 13,
              fontWeight: FontWeight.w600,
              color: tokens.inkSoft,
            ),
          ),
          const SizedBox(height: 8),
          TextField(
            controller: _details,
            maxLines: 3,
            style: TextStyle(color: tokens.ink, fontSize: 14, height: 1.5),
            decoration: InputDecoration(
              filled: true,
              fillColor: tokens.background,
              contentPadding: const EdgeInsets.all(14),
              enabledBorder: OutlineInputBorder(
                borderRadius: BorderRadius.circular(14),
                borderSide: BorderSide(color: tokens.borderStrong),
              ),
              focusedBorder: OutlineInputBorder(
                borderRadius: BorderRadius.circular(14),
                borderSide: BorderSide(color: tokens.copper),
              ),
            ),
          ),
          const SizedBox(height: 6),
          AppSwitchRow(
            title: 'Include this report with my message',
            subtitle: widget.contextLabel == null
                ? 'No report context is available yet.'
                : 'So we can see what you saw',
            value: _includeReport && widget.contextLabel != null,
            onChanged: widget.contextLabel == null
                ? null
                : (value) => setState(() => _includeReport = value),
          ),
          if (sent) ...<Widget>[
            const SizedBox(height: 14),
            AppStatusBanner(
              key: const ValueKey('report-problem-unavailable'),
              message: _result!.message.isEmpty
                  ? 'Report a problem is not available yet.'
                  : _result!.message,
              tone: AppStatusTone.error,
            ),
          ],
          const SizedBox(height: 20),
          Row(
            children: <Widget>[
              Expanded(
                child: AppPrimaryButton(
                  label: 'Cancel',
                  tone: AppButtonTone.secondary,
                  onPressed: _submitting
                      ? null
                      : (widget.onBack ??
                            () => Navigator.of(context).maybePop()),
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: AppPrimaryButton(
                  key: const ValueKey('report-problem-submit'),
                  label: 'Send report',
                  loading: _submitting,
                  onPressed: _submit,
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

/// Menampilkan satu pilihan alasan laporan dengan indikator radio.
class _ReasonOption extends StatelessWidget {
  const _ReasonOption({
    required this.label,
    required this.selected,
    required this.onTap,
  });

  final String label;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return InkWell(
      onTap: onTap,
      child: Container(
        constraints: const BoxConstraints(minHeight: 52),
        padding: const EdgeInsets.symmetric(horizontal: 4),
        decoration: BoxDecoration(
          border: Border(top: BorderSide(color: tokens.borderSoft)),
        ),
        child: Row(
          children: <Widget>[
            Container(
              width: 24,
              height: 24,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                border: Border.all(
                  color: selected ? tokens.copper : tokens.inkFaint,
                  width: 2,
                ),
              ),
              child: selected
                  ? Center(
                      child: Container(
                        width: 12,
                        height: 12,
                        decoration: BoxDecoration(
                          color: tokens.copper,
                          shape: BoxShape.circle,
                        ),
                      ),
                    )
                  : null,
            ),
            const SizedBox(width: 14),
            Expanded(
              child: Text(
                label,
                style: TextStyle(
                  fontSize: 15,
                  fontWeight: selected ? FontWeight.w700 : FontWeight.w600,
                  color: tokens.ink,
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
