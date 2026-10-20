// Menyediakan bilah aksi bawah wizard onboarding beserta banner status.
// Seluruh tombol memakai komponen bersama dan warna dari token tema aktif.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_state_views.dart';
import 'onboarding_welcome_models.dart';

/// Menampilkan status dan aksi yang sesuai dengan langkah wizard aktif.
class OnboardingWizardFooter extends StatelessWidget {
  /// Membuat footer dengan jumlah pilihan, status, dan callback per langkah.
  const OnboardingWizardFooter({
    super.key,
    required this.stepIndex,
    required this.selectedCount,
    required this.saving,
    required this.failureMessage,
    required this.notice,
    required this.onContinueTopics,
    required this.onBackToTopics,
    required this.onContinueFormat,
    required this.onFinish,
  });

  final int stepIndex;
  final int selectedCount;
  final bool saving;
  final String? failureMessage;
  final String? notice;
  final VoidCallback? onContinueTopics;
  final VoidCallback onBackToTopics;
  final VoidCallback? onContinueFormat;
  final VoidCallback onFinish;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Container(
      decoration: BoxDecoration(
        color: tokens.surface,
        border: Border(top: BorderSide(color: tokens.border)),
      ),
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 16),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          if (failureMessage != null || notice != null) ...<Widget>[
            AppStatusBanner(
              key: const ValueKey('onboarding-status'),
              message: failureMessage ?? notice!,
              tone: failureMessage == null
                  ? AppStatusTone.success
                  : AppStatusTone.error,
            ),
            const SizedBox(height: 10),
          ],
          switch (stepIndex) {
            0 => _topicsFooter(tokens),
            1 => _formatFooter(),
            _ => _notifyFooter(),
          },
        ],
      ),
    );
  }

  /// Membentuk footer langkah topics dengan jumlah pilihan dan Continue.
  Widget _topicsFooter(AppThemeTokens tokens) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Text(
          '$selectedCount selected · max $onboardingMaxTopics',
          style: TextStyle(
            fontSize: 13,
            fontWeight: FontWeight.w600,
            color: tokens.inkSoft,
          ),
        ),
        const SizedBox(height: 10),
        AppPrimaryButton(
          key: const ValueKey('onboarding-topics-continue'),
          label: 'Continue',
          expand: true,
          loading: saving,
          onPressed: selectedCount == 0 || saving ? null : onContinueTopics,
        ),
      ],
    );
  }

  /// Membentuk footer langkah format dengan Back dan Continue.
  Widget _formatFooter() {
    return Row(
      children: <Widget>[
        Expanded(
          child: AppPrimaryButton(
            key: const ValueKey('onboarding-format-back'),
            label: 'Back',
            tone: AppButtonTone.secondary,
            onPressed: saving ? null : onBackToTopics,
          ),
        ),
        const SizedBox(width: 10),
        Expanded(
          child: AppPrimaryButton(
            key: const ValueKey('onboarding-format-continue'),
            label: 'Continue',
            loading: saving,
            onPressed: saving ? null : onContinueFormat,
          ),
        ),
      ],
    );
  }

  /// Membentuk footer langkah notify dengan dua jalan menyelesaikan wizard.
  Widget _notifyFooter() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        AppPrimaryButton(
          key: const ValueKey('onboarding-allow-notifications'),
          label: 'Allow notifications',
          expand: true,
          loading: saving,
          onPressed: saving ? null : onFinish,
        ),
        const SizedBox(height: 4),
        Center(
          child: AppTextLink(
            key: const ValueKey('onboarding-not-now'),
            label: 'Not now',
            onPressed: saving ? null : onFinish,
          ),
        ),
      ],
    );
  }
}
