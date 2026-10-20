// Menampilkan instruksi verifikasi email dan kirim ulang tautan nyata.
// Deep link tidak dibangun; verifikasi diselesaikan di luar aplikasi.

import 'dart:async';

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_state_views.dart';
import 'auth_repository.dart';
import 'auth_widgets.dart';

/// Layar menunggu konfirmasi email dengan aksi kirim ulang.
class VerifyEmailScreen extends StatefulWidget {
  /// Membuat layar verifikasi dengan repository dan email tujuan.
  const VerifyEmailScreen({
    super.key,
    required this.repository,
    required this.email,
    this.onBack,
    this.onSignIn,
    this.onOpenEmailApp,
  });

  final AuthRepository repository;
  final String email;
  final VoidCallback? onBack;
  final VoidCallback? onSignIn;
  final VoidCallback? onOpenEmailApp;

  @override
  State<VerifyEmailScreen> createState() => _VerifyEmailScreenState();
}

class _VerifyEmailScreenState extends State<VerifyEmailScreen> {
  static const int _resendCooldownSeconds = 42;

  Timer? _timer;
  int _countdown = 0;
  bool _sending = false;
  String? _notice;
  String? _error;

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _resend() async {
    if (_sending || _countdown > 0) return;
    setState(() {
      _sending = true;
      _notice = null;
      _error = null;
    });
    final result = await widget.repository.resendVerification(
      email: widget.email,
    );
    if (!mounted) return;
    setState(() {
      _sending = false;
      if (result.isSuccess) {
        _notice = 'Tautan konfirmasi telah dikirim ulang.';
        _startCountdown();
      } else {
        _error = result.safeMessage;
      }
    });
  }

  void _startCountdown() {
    _timer?.cancel();
    setState(() => _countdown = _resendCooldownSeconds);
    _timer = Timer.periodic(const Duration(seconds: 1), (timer) {
      if (!mounted) {
        timer.cancel();
        return;
      }
      setState(() {
        _countdown -= 1;
        if (_countdown <= 0) {
          _countdown = 0;
          timer.cancel();
        }
      });
    });
  }

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final cooldownActive = _countdown > 0;
    return Scaffold(
      backgroundColor: tokens.background,
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(28, 160, 28, 32),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              const AuthIconBadge(icon: Icons.mark_email_unread_outlined),
              const SizedBox(height: 24),
              const AuthPageHeading(
                title: 'Confirm your email',
                titleFontSize: 30,
              ),
              const SizedBox(height: 12),
              Text.rich(
                TextSpan(
                  style: TextStyle(
                    fontSize: 15,
                    height: 1.55,
                    color: tokens.ink2,
                  ),
                  children: <InlineSpan>[
                    const TextSpan(text: 'We sent a confirmation link to '),
                    TextSpan(
                      text: widget.email,
                      style: TextStyle(
                        fontWeight: FontWeight.w700,
                        color: tokens.ink,
                      ),
                    ),
                    const TextSpan(
                      text:
                          '. Open it on this device to finish setting up your account.',
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 32),
              if (widget.onOpenEmailApp != null) ...<Widget>[
                AppPrimaryButton(
                  label: 'Open email app',
                  expand: true,
                  onPressed: widget.onOpenEmailApp,
                ),
                const SizedBox(height: 10),
              ],
              AppPrimaryButton(
                key: const ValueKey('verify-resend'),
                label: cooldownActive
                    ? 'Resend link in 0:${_countdown.toString().padLeft(2, '0')}'
                    : 'Resend link',
                expand: true,
                tone: AppButtonTone.secondary,
                loading: _sending,
                onPressed: cooldownActive ? null : _resend,
              ),
              if (_notice != null) ...<Widget>[
                const SizedBox(height: 12),
                AppStatusBanner(message: _notice!, tone: AppStatusTone.success),
              ],
              if (_error != null) ...<Widget>[
                const SizedBox(height: 12),
                AppStatusBanner(message: _error!, tone: AppStatusTone.error),
              ],
              const SizedBox(height: 6),
              Center(
                child: AppTextLink(
                  label: 'Use a different email',
                  onPressed: widget.onBack,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
