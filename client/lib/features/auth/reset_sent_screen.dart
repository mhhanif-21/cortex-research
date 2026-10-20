// Menampilkan konfirmasi tautan reset terkirim sesuai board ResetSent.
// Kirim ulang memanggil endpoint recover nyata dan tidak mengklaim sukses saat gagal.

import 'dart:async';

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_state_views.dart';
import 'auth_repository.dart';
import 'auth_widgets.dart';

/// Layar konfirmasi email reset dengan aksi kirim ulang.
class ResetSentScreen extends StatefulWidget {
  /// Membuat layar dengan email tujuan, repository, dan aksi kembali masuk.
  const ResetSentScreen({
    super.key,
    required this.email,
    this.repository,
    this.onSignIn,
  });

  final String email;
  final AuthRepository? repository;
  final VoidCallback? onSignIn;

  @override
  State<ResetSentScreen> createState() => _ResetSentScreenState();
}

class _ResetSentScreenState extends State<ResetSentScreen> {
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
    final repository = widget.repository;
    if (repository == null || _sending || _countdown > 0) return;
    setState(() {
      _sending = true;
      _notice = null;
      _error = null;
    });
    final result = await repository.requestPasswordReset(email: widget.email);
    if (!mounted) return;
    setState(() {
      _sending = false;
      if (result.isSuccess) {
        _notice = 'Tautan reset telah dikirim ulang.';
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
    final canResend = widget.repository != null && !cooldownActive;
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
                title: 'Check your email',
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
                    const TextSpan(text: 'If an account exists for '),
                    TextSpan(
                      text: widget.email,
                      style: TextStyle(
                        fontWeight: FontWeight.w700,
                        color: tokens.ink,
                      ),
                    ),
                    const TextSpan(
                      text:
                          ', a link to reset your password is on its way. It can take a minute to arrive.',
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 32),
              AppPrimaryButton(
                key: const ValueKey('reset-back-to-sign-in'),
                label: 'Back to sign in',
                expand: true,
                onPressed: widget.onSignIn,
              ),
              if (_notice != null) ...<Widget>[
                const SizedBox(height: 12),
                AppStatusBanner(message: _notice!, tone: AppStatusTone.success),
              ],
              if (_error != null) ...<Widget>[
                const SizedBox(height: 12),
                AppStatusBanner(message: _error!, tone: AppStatusTone.error),
              ],
              if (widget.repository != null) ...<Widget>[
                const SizedBox(height: 6),
                Center(
                  child: AppTextLink(
                    key: const ValueKey('reset-resend'),
                    label: cooldownActive
                        ? 'Resend link in 0:${_countdown.toString().padLeft(2, '0')}'
                        : 'Resend link',
                    onPressed: canResend ? _resend : null,
                  ),
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}
