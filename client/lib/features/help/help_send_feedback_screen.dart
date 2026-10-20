// Menyediakan layar kirim feedback dan layar konfirmasi terkirim.
// Sukses hanya ditampilkan bila FeedbackPort benar-benar mengembalikan terkirim.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_fields.dart';
import '../../core/ui/app_state_views.dart';
import 'feedback_port.dart';
import 'help_content.dart';
import 'help_scaffold.dart';
import 'help_sent_view.dart';

/// Menetapkan kategori umpan balik pada layar Send feedback.
enum FeedbackCategory { idea, problem, other }

/// Menyediakan label kategori untuk tampilan dan konteks kiriman.
extension FeedbackCategoryLabel on FeedbackCategory {
  /// Mengembalikan label kategori yang tampil pada layar.
  String get label => switch (this) {
    FeedbackCategory.idea => 'Idea',
    FeedbackCategory.problem => 'Problem',
    FeedbackCategory.other => 'Other',
  };
}

/// Layar kirim feedback dengan validasi lokal dan state belum tersedia jujur.
class SendFeedbackScreen extends StatefulWidget {
  /// Membuat layar feedback dengan port kiriman dan callback hasil.
  const SendFeedbackScreen({
    super.key,
    this.port = const UnavailableFeedbackPort(),
    this.contactEmail,
    this.onDone,
    this.onBackToHelp,
    this.onBack,
  });

  final FeedbackPort port;
  final String? contactEmail;
  final VoidCallback? onDone;
  final VoidCallback? onBackToHelp;
  final VoidCallback? onBack;

  @override
  State<SendFeedbackScreen> createState() => _SendFeedbackScreenState();
}

class _SendFeedbackScreenState extends State<SendFeedbackScreen> {
  final TextEditingController _message = TextEditingController();
  FeedbackCategory _category = FeedbackCategory.problem;
  FeedbackResult? _result;
  String? _error;
  bool _submitting = false;

  @override
  void dispose() {
    _message.dispose();
    super.dispose();
  }

  /// Mengirim feedback setelah validasi lokal dan menampilkan hasil jujur.
  Future<void> _submit() async {
    final message = _message.text.trim();
    if (message.isEmpty) {
      setState(() => _error = 'Please describe your feedback.');
      return;
    }
    setState(() {
      _submitting = true;
      _error = null;
      _result = null;
    });
    final result = await widget.port.submit(
      FeedbackSubmission(
        kind: FeedbackKind.feedback,
        message: message,
        contactEmail: widget.contactEmail,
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
      return FeedbackSentScreen(
        onDone: widget.onDone,
        onBackToHelp: widget.onBackToHelp,
      );
    }
    final sent = _result != null && !_result!.isSent;
    return HelpScaffold(
      title: HelpContent.feedbackTitle,
      subtitle: HelpContent.feedbackSubtitle,
      onBack: widget.onBack,
      child: ListView(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 24),
        children: <Widget>[
          AppSegmentedControl<FeedbackCategory>(
            segments: <ButtonSegment<FeedbackCategory>>[
              for (final category in FeedbackCategory.values)
                ButtonSegment<FeedbackCategory>(
                  value: category,
                  label: Text(category.label),
                ),
            ],
            selected: <FeedbackCategory>{_category},
            onSelectionChanged: (selection) =>
                setState(() => _category = selection.first),
          ),
          const SizedBox(height: 20),
          _FeedbackMessageField(
            key: const ValueKey('feedback-message'),
            controller: _message,
            label: HelpContent.feedbackFieldLabel,
            maxLength: HelpContent.feedbackMaxLength,
            onChanged: (_) {
              if (_error != null) setState(() => _error = null);
            },
          ),
          const SizedBox(height: 6),
          AppSwitchRow(
            title: 'Include app info',
            subtitle:
                'App version, device model and OS version. No papers or reports.',
            value: false,
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(4, 4, 4, 0),
            child: Text(
              'App info is not collected yet.',
              style: TextStyle(
                fontSize: 12,
                color: context.appThemeTokens.inkSoft,
              ),
            ),
          ),
          const SizedBox(height: 14),
          Text(
            widget.contactEmail == null
                ? 'We reply if your note needs an answer.'
                : 'We reply to ${widget.contactEmail} if your note needs an answer.',
            style: TextStyle(
              fontSize: 13,
              height: 1.5,
              color: context.appThemeTokens.inkSoft,
            ),
          ),
          if (_error != null) ...<Widget>[
            const SizedBox(height: 14),
            AppStatusBanner(
              key: const ValueKey('feedback-error'),
              message: _error!,
              tone: AppStatusTone.error,
            ),
          ],
          if (sent) ...<Widget>[
            const SizedBox(height: 14),
            AppStatusBanner(
              key: const ValueKey('feedback-unavailable'),
              message: _result!.message.isEmpty
                  ? 'Feedback is not available yet.'
                  : _result!.message,
              tone: AppStatusTone.error,
            ),
          ],
          const SizedBox(height: 20),
          AppPrimaryButton(
            key: const ValueKey('feedback-submit'),
            label: 'Send feedback',
            expand: true,
            loading: _submitting,
            onPressed: _submit,
          ),
        ],
      ),
    );
  }
}

/// Layar konfirmasi feedback terkirim seusai port mengembalikan sukses.
class FeedbackSentScreen extends StatelessWidget {
  /// Membuat layar konfirmasi dengan aksi selesai dan kembali ke bantuan.
  const FeedbackSentScreen({super.key, this.onDone, this.onBackToHelp});

  final VoidCallback? onDone;
  final VoidCallback? onBackToHelp;

  @override
  Widget build(BuildContext context) {
    return HelpSentView(
      title: HelpContent.feedbackSentTitle,
      message: HelpContent.feedbackSentBody,
      primaryLabel: 'Done',
      onPrimary: onDone,
      secondaryLabel: 'Back to Help',
      onSecondary: onBackToHelp,
    );
  }
}

/// Menampilkan kolom pesan panjang dengan label dan penghitung karakter.
class _FeedbackMessageField extends StatelessWidget {
  const _FeedbackMessageField({
    super.key,
    required this.controller,
    required this.label,
    required this.maxLength,
    this.onChanged,
  });

  final TextEditingController controller;
  final String label;
  final int maxLength;
  final ValueChanged<String>? onChanged;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(
          label,
          style: TextStyle(
            fontSize: 13,
            fontWeight: FontWeight.w600,
            color: tokens.inkSoft,
          ),
        ),
        const SizedBox(height: 8),
        TextField(
          controller: controller,
          onChanged: onChanged,
          maxLines: 6,
          maxLength: maxLength,
          style: TextStyle(color: tokens.ink, fontSize: 15, height: 1.5),
          decoration: InputDecoration(
            filled: true,
            fillColor: tokens.surface,
            counterStyle: TextStyle(fontSize: 12, color: tokens.inkSoft),
            contentPadding: const EdgeInsets.all(14),
            enabledBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(14),
              borderSide: BorderSide(color: tokens.border),
            ),
            focusedBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(14),
              borderSide: BorderSide(color: tokens.copper),
            ),
          ),
        ),
      ],
    );
  }
}
