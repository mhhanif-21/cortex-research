// Menampilkan state tautan verifikasi kedaluwarsa dengan kirim ulang nyata.
// Pengiriman ulang memanggil endpoint resend dan menampilkan hasil jujur.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_state_views.dart';
import 'auth_repository.dart';
import 'auth_widgets.dart';

/// Layar tautan verifikasi kedaluwarsa dengan aksi kirim tautan baru.
class VerifyExpiredScreen extends StatefulWidget {
  /// Membuat layar dengan repository dan email tujuan.
  const VerifyExpiredScreen({
    super.key,
    required this.repository,
    required this.email,
    this.onBack,
    this.onSignIn,
  });

  final AuthRepository repository;
  final String email;
  final VoidCallback? onBack;
  final VoidCallback? onSignIn;

  @override
  State<VerifyExpiredScreen> createState() => _VerifyExpiredScreenState();
}

class _VerifyExpiredScreenState extends State<VerifyExpiredScreen> {
  bool _sending = false;
  String? _notice;
  String? _error;

  Future<void> _sendNewLink() async {
    if (_sending) return;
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
        _notice = 'Tautan konfirmasi baru telah dikirim.';
      } else {
        _error = result.safeMessage;
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Scaffold(
      backgroundColor: tokens.background,
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(28, 160, 28, 32),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              const AuthIconBadge(
                icon: Icons.schedule_outlined,
                tone: AuthBadgeTone.copper,
              ),
              const SizedBox(height: 24),
              const AuthPageHeading(
                title: 'This link has expired',
                message:
                    'Confirmation links work for 24 hours. We can send you a new one.',
                titleFontSize: 30,
              ),
              const SizedBox(height: 32),
              AppPrimaryButton(
                key: const ValueKey('verify-expired-send'),
                label: 'Send a new link',
                expand: true,
                loading: _sending,
                onPressed: _sendNewLink,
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
                  label: 'Back to sign in',
                  onPressed: widget.onSignIn ?? widget.onBack,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
