// Purpose: menampilkan detail kegagalan laporan dengan alasan job yang sudah aman.
// Layar tidak pernah menampilkan kode internal, jejak tumpukan, atau detail penyedia.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_state_views.dart';
import '../../core/utils/date_time.dart';
import 'pending_models.dart';

/// Layar detail satu laporan yang gagal pada tab Failed Activity.
class FailedDetailScreen extends StatelessWidget {
  const FailedDetailScreen({super.key, required this.pending, this.onRetry});

  final PendingPaper pending;
  final VoidCallback? onRetry;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final paper = pending.paper;
    return Scaffold(
      key: const ValueKey('failed-detail'),
      backgroundColor: tokens.background,
      appBar: AppBar(
        title: const Text('Report failed'),
        backgroundColor: tokens.surface,
        foregroundColor: tokens.ink,
        surfaceTintColor: tokens.surface,
        elevation: 0,
      ),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(24, 16, 24, 32),
        children: <Widget>[
          if (paper.category.isNotEmpty)
            Align(
              alignment: Alignment.centerLeft,
              child: AppChip(label: paper.category, tone: AppChipTone.category),
            ),
          const SizedBox(height: 14),
          Text(
            paper.title,
            style: TextStyle(
              fontSize: 23,
              fontWeight: FontWeight.w700,
              height: 1.25,
              color: tokens.ink,
            ),
          ),
          const SizedBox(height: 8),
          Text(
            paper.authors,
            style: TextStyle(fontSize: 14, color: tokens.inkSoft),
          ),
          const SizedBox(height: 20),
          Divider(color: tokens.border, height: 1),
          const SizedBox(height: 18),
          Row(
            children: <Widget>[
              Text(
                'Failed',
                style: TextStyle(
                  fontSize: 16,
                  fontWeight: FontWeight.w700,
                  color: tokens.terracottaText,
                ),
              ),
              const Spacer(),
              Flexible(
                child: Text(
                  'Updated ${formatDayMonthYearTime(pending.deferredAtUtc.toLocal())}',
                  textAlign: TextAlign.right,
                  style: TextStyle(fontSize: 12, color: tokens.inkSoft),
                ),
              ),
            ],
          ),
          const SizedBox(height: 20),
          _FailedStep(
            title: 'Queue',
            detail: 'The request was accepted.',
            state: _StepState.done,
          ),
          _FailedStep(
            title: 'AI analysis',
            detail: _safeReason(pending.failureReason),
            state: _StepState.failed,
            reasonKey: const ValueKey('failed-detail-reason'),
          ),
          const _FailedStep(
            title: 'Complete',
            detail: 'The report opens in Reader.',
            state: _StepState.pending,
            last: true,
          ),
          const SizedBox(height: 20),
          AppStatusBanner(
            tone: AppStatusTone.info,
            message:
                'Retrying starts a new attempt. The paper and format stay the same.',
          ),
          const SizedBox(height: 20),
          if (onRetry != null)
            AppPrimaryButton(
              key: const ValueKey('failed-detail-retry'),
              label: 'Retry',
              icon: Icons.refresh,
              onPressed: () {
                onRetry!.call();
                Navigator.of(context).pop();
              },
              expand: true,
            ),
          const SizedBox(height: 10),
          AppPrimaryButton(
            label: 'Back to Activity',
            tone: AppButtonTone.secondary,
            onPressed: () => Navigator.of(context).pop(),
            expand: true,
          ),
        ],
      ),
    );
  }

  /// Mengembalikan alasan aman dan menolak teks yang menyerupai detail internal.
  static String _safeReason(String? reason) {
    const fallback = 'The AI step did not finish. Nothing was saved.';
    if (reason == null || reason.trim().isEmpty) return fallback;
    final lowered = reason.toLowerCase();
    const forbidden = <String>[
      'traceback',
      'exception',
      'stack',
      'http',
      'token',
      'provider_',
    ];
    if (forbidden.any(lowered.contains)) return fallback;
    return reason.trim();
  }
}

enum _StepState { done, failed, pending }

/// Satu baris linimasa langkah kegagalan dengan penanda dan detail aman.
class _FailedStep extends StatelessWidget {
  const _FailedStep({
    required this.title,
    required this.detail,
    required this.state,
    this.last = false,
    this.reasonKey,
  });

  final String title;
  final String detail;
  final _StepState state;
  final bool last;
  final Key? reasonKey;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final (dotColor, iconColor, icon) = switch (state) {
      _StepState.done => (tokens.sage, tokens.onSage, Icons.check),
      _StepState.failed => (
        tokens.terracotta,
        tokens.onTerracotta,
        Icons.close,
      ),
      _StepState.pending => (tokens.borderStrong, tokens.inkFaint, null),
    };
    final titleColor = switch (state) {
      _StepState.done => tokens.ink,
      _StepState.failed => tokens.terracottaText,
      _StepState.pending => tokens.inkSoft,
    };

    return IntrinsicHeight(
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Column(
            children: <Widget>[
              Container(
                width: 32,
                height: 32,
                decoration: BoxDecoration(
                  color: dotColor,
                  shape: BoxShape.circle,
                ),
                child: icon == null
                    ? null
                    : Icon(icon, size: 17, color: iconColor),
              ),
              if (!last)
                Expanded(child: Container(width: 2, color: tokens.border)),
            ],
          ),
          const SizedBox(width: 16),
          Expanded(
            child: Padding(
              padding: EdgeInsets.only(bottom: last ? 0 : 20),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    title,
                    style: TextStyle(
                      fontSize: 15,
                      fontWeight: FontWeight.w600,
                      color: titleColor,
                    ),
                  ),
                  const SizedBox(height: 3),
                  Text(
                    detail,
                    key: reasonKey,
                    style: TextStyle(
                      fontSize: 13,
                      height: 1.45,
                      color: tokens.ink2,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}
