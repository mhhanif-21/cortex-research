// Menampilkan layar pendaftaran akun sesuai board SignUp dan SignUpError.
// Pendaftaran memakai endpoint nyata dan tidak pernah mengklaim sukses saat gagal.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_fields.dart';
import '../../core/ui/app_state_views.dart';
import 'auth_repository.dart';
import 'auth_validation.dart';
import 'auth_widgets.dart';

/// Layar pendaftaran dengan validasi lokal dan hasil penyedia yang jujur.
class SignUpScreen extends StatefulWidget {
  /// Membuat layar pendaftaran dengan repository dan aksi navigasi.
  const SignUpScreen({
    super.key,
    required this.repository,
    this.onBack,
    this.onSignIn,
    this.onCompleted,
    this.onVerificationRequired,
  });

  final AuthRepository repository;
  final VoidCallback? onBack;
  final VoidCallback? onSignIn;
  final VoidCallback? onCompleted;
  final ValueChanged<String>? onVerificationRequired;

  @override
  State<SignUpScreen> createState() => _SignUpScreenState();
}

class _SignUpScreenState extends State<SignUpScreen> {
  late final TextEditingController _email;
  late final TextEditingController _password;
  bool _agreed = false;
  bool _submitting = false;
  String? _error;
  String? _emailError;
  String? _passwordError;

  @override
  void initState() {
    super.initState();
    _email = TextEditingController();
    _password = TextEditingController();
    _password.addListener(_onPasswordChanged);
  }

  @override
  void dispose() {
    _password.removeListener(_onPasswordChanged);
    _email.dispose();
    _password.dispose();
    super.dispose();
  }

  void _onPasswordChanged() {
    if (mounted) setState(() {});
  }

  Future<void> _submit() async {
    final emailError = validateAuthEmail(_email.text);
    final passwordError = validateNewPassword(_password.text);
    final agreedError = _agreed
        ? null
        : 'Anda harus menyetujui Ketentuan dan Kebijakan Privasi.';
    setState(() {
      _emailError = emailError;
      _passwordError = passwordError;
      _error = agreedError;
    });
    if (emailError != null || passwordError != null || agreedError != null) {
      return;
    }
    setState(() {
      _submitting = true;
      _error = null;
    });
    final result = await widget.repository.signUp(
      email: _email.text,
      password: _password.text,
    );
    if (!mounted) return;
    setState(() => _submitting = false);
    switch (result.kind) {
      case AuthResultKind.success:
        widget.onCompleted?.call();
        break;
      case AuthResultKind.verificationRequired:
        widget.onVerificationRequired?.call(_email.text.trim());
        break;
      case AuthResultKind.alreadyRegistered:
        setState(() => _emailError = result.safeMessage);
        break;
      default:
        setState(() => _error = result.safeMessage);
    }
  }

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final password = _password.text;
    return Scaffold(
      backgroundColor: tokens.background,
      body: SafeArea(
        child: Column(
          children: <Widget>[
            AuthBackHeader(title: 'Create account', onBack: widget.onBack),
            Expanded(
              child: SingleChildScrollView(
                padding: const EdgeInsets.fromLTRB(24, 18, 24, 28),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: <Widget>[
                    const AuthPageHeading(
                      title: 'Create your account',
                      message:
                          'Get a daily list of papers and a report for each one you pick.',
                    ),
                    const SizedBox(height: 24),
                    AppTextField(
                      key: const ValueKey('signup-email-field'),
                      label: 'Email',
                      controller: _email,
                      keyboardType: TextInputType.emailAddress,
                      textInputAction: TextInputAction.next,
                      errorText: _emailError,
                    ),
                    const SizedBox(height: 18),
                    AppTextField(
                      key: const ValueKey('signup-password-field'),
                      label: 'Password',
                      controller: _password,
                      obscureText: true,
                      textInputAction: TextInputAction.done,
                      errorText: _passwordError,
                      onSubmitted: (_) => _submit(),
                    ),
                    const SizedBox(height: 12),
                    AuthRequirement(
                      label: 'At least 8 characters',
                      met: password.length >= 8,
                    ),
                    const SizedBox(height: 6),
                    AuthRequirement(
                      label: 'A letter and a number',
                      met:
                          RegExp(r'[A-Za-z]').hasMatch(password) &&
                          RegExp(r'[0-9]').hasMatch(password),
                    ),
                    const SizedBox(height: 20),
                    AppCheckboxRow(
                      key: const ValueKey('signup-terms'),
                      title:
                          'I agree to the Terms of use and the Privacy policy.',
                      value: _agreed,
                      onChanged: (value) =>
                          setState(() => _agreed = value ?? false),
                    ),
                    if (_error != null) ...<Widget>[
                      const SizedBox(height: 12),
                      KeyedSubtree(
                        key: const ValueKey('signup-error'),
                        child: AppStatusBanner(
                          message: _error!,
                          tone: AppStatusTone.error,
                        ),
                      ),
                    ],
                    const SizedBox(height: 20),
                    AppPrimaryButton(
                      key: const ValueKey('signup-submit'),
                      label: 'Create account',
                      expand: true,
                      loading: _submitting,
                      onPressed: _submit,
                    ),
                    const SizedBox(height: 14),
                    Wrap(
                      alignment: WrapAlignment.center,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: <Widget>[
                        Text(
                          'Already have an account?',
                          style: TextStyle(fontSize: 13, color: tokens.inkSoft),
                        ),
                        AppTextLink(
                          label: 'Sign in',
                          onPressed: widget.onSignIn,
                        ),
                      ],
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
