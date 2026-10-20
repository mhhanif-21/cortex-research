// Menampilkan layar lupa kata sandi sesuai board ForgotPassword.
// Email divalidasi lokal sebelum endpoint recover dipanggil dan klaim terkirim
// hanya muncul saat endpoint benar-benar mengembalikan sukses.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_fields.dart';
import '../../core/ui/app_state_views.dart';
import 'auth_repository.dart';
import 'auth_validation.dart';
import 'auth_widgets.dart';
import 'reset_sent_screen.dart';

/// Layar permintaan tautan reset kata sandi.
class ForgotPasswordScreen extends StatefulWidget {
  /// Membuat layar dengan repository dan aksi navigasi.
  const ForgotPasswordScreen({
    super.key,
    required this.repository,
    this.onBack,
    this.onSignIn,
  });

  final AuthRepository repository;
  final VoidCallback? onBack;
  final VoidCallback? onSignIn;

  @override
  State<ForgotPasswordScreen> createState() => _ForgotPasswordScreenState();
}

class _ForgotPasswordScreenState extends State<ForgotPasswordScreen> {
  late final TextEditingController _email;
  bool _submitting = false;
  String? _emailError;
  String? _error;

  @override
  void initState() {
    super.initState();
    _email = TextEditingController();
  }

  @override
  void dispose() {
    _email.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final emailError = validateAuthEmail(_email.text);
    setState(() {
      _emailError = emailError;
      _error = null;
    });
    if (emailError != null) return;
    setState(() => _submitting = true);
    final result = await widget.repository.requestPasswordReset(
      email: _email.text,
    );
    if (!mounted) return;
    setState(() => _submitting = false);
    if (result.isSuccess) {
      await Navigator.of(context).push(
        MaterialPageRoute<void>(
          builder: (_) => ResetSentScreen(
            email: _email.text.trim(),
            repository: widget.repository,
            onSignIn: widget.onSignIn,
          ),
        ),
      );
      return;
    }
    setState(() => _error = result.safeMessage);
  }

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Scaffold(
      backgroundColor: tokens.background,
      body: SafeArea(
        child: Column(
          children: <Widget>[
            AuthBackHeader(title: 'Reset password', onBack: widget.onBack),
            Expanded(
              child: SingleChildScrollView(
                padding: const EdgeInsets.fromLTRB(24, 18, 24, 28),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: <Widget>[
                    const AuthPageHeading(
                      title: 'Forgot your password?',
                      message:
                          'Enter the email you sign in with. We will send you a link to choose a new password.',
                    ),
                    const SizedBox(height: 26),
                    AppTextField(
                      key: const ValueKey('forgot-email-field'),
                      label: 'Email',
                      controller: _email,
                      keyboardType: TextInputType.emailAddress,
                      textInputAction: TextInputAction.done,
                      errorText: _emailError,
                      onSubmitted: (_) => _submit(),
                    ),
                    if (_error != null) ...<Widget>[
                      const SizedBox(height: 12),
                      KeyedSubtree(
                        key: const ValueKey('forgot-error'),
                        child: AppStatusBanner(
                          message: _error!,
                          tone: AppStatusTone.error,
                        ),
                      ),
                    ],
                    const SizedBox(height: 24),
                    AppPrimaryButton(
                      key: const ValueKey('forgot-submit'),
                      label: 'Send reset link',
                      expand: true,
                      loading: _submitting,
                      onPressed: _submit,
                    ),
                    const SizedBox(height: 8),
                    Center(
                      child: AppTextLink(
                        label: 'Back to sign in',
                        onPressed: widget.onSignIn,
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
