// Menampilkan layar masuk email dan kata sandi sesuai board SignIn dan SignInError.
// Kredensial, token, dan detail penyedia tidak pernah ditampilkan ke pengguna.

import 'package:flutter/material.dart';
import '../../core/branding/cortex_brand.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_fields.dart';
import '../../core/ui/app_state_views.dart';
import '../onboarding/onboarding_controller.dart';
import 'auth_repository.dart';
import 'email_verified_screen.dart';
import 'forgot_password_screen.dart';
import 'sign_up_screen.dart';
import 'verify_email_screen.dart';

/// Layar masuk pemilik dengan pesan aman untuk setiap kegagalan.
class SignInScreen extends StatefulWidget {
  /// Membuat layar masuk dengan controller dan aksi lanjutan.
  const SignInScreen({
    super.key,
    required this.controller,
    required this.onAuthenticated,
    this.authRepository,
    this.allowRegistration = false,
    this.onCreateAccount,
    this.onForgotPassword,
  });

  final OnboardingController controller;
  final VoidCallback onAuthenticated;
  final AuthRepository? authRepository;
  final bool allowRegistration;
  final VoidCallback? onCreateAccount;
  final VoidCallback? onForgotPassword;

  @override
  State<SignInScreen> createState() => _SignInScreenState();
}

class _SignInScreenState extends State<SignInScreen> {
  late final TextEditingController _email;
  late final TextEditingController _password;

  OnboardingController get controller => widget.controller;

  @override
  void initState() {
    super.initState();
    _email = TextEditingController();
    _password = TextEditingController();
    controller.addListener(_onStateChanged);
  }

  @override
  void didUpdateWidget(SignInScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.controller != widget.controller) {
      oldWidget.controller.removeListener(_onStateChanged);
      widget.controller.addListener(_onStateChanged);
    }
  }

  @override
  void dispose() {
    controller.removeListener(_onStateChanged);
    _email.dispose();
    _password.dispose();
    super.dispose();
  }

  void _onStateChanged() {
    if (mounted) setState(() {});
  }

  Future<void> _submit() async {
    final authenticated = await controller.signIn(
      email: _email.text,
      password: _password.text,
    );
    if (!mounted || !authenticated) return;
    if (controller.consumeEmailJustVerified()) {
      await Navigator.of(context).push(
        MaterialPageRoute<void>(
          builder: (_) =>
              EmailVerifiedScreen(onContinue: widget.onAuthenticated),
        ),
      );
      return;
    }
    widget.onAuthenticated();
  }

  /// Membuka pendaftaran melalui callback lead atau layar auth mandiri.
  void _openCreateAccount() {
    final callback = widget.onCreateAccount;
    if (callback != null) {
      callback();
      return;
    }
    final repository = widget.authRepository;
    if (repository == null) return;
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (routeContext) => SignUpScreen(
          repository: repository,
          onBack: () => Navigator.of(routeContext).maybePop(),
          onSignIn: () => Navigator.of(routeContext).maybePop(),
          onCompleted: () {
            Navigator.of(context).popUntil((route) => route.isFirst);
            widget.onAuthenticated();
          },
          onVerificationRequired: (email) {
            Navigator.of(routeContext).pushReplacement(
              MaterialPageRoute<void>(
                builder: (_) => VerifyEmailScreen(
                  repository: repository,
                  email: email,
                  onBack: () =>
                      Navigator.of(context).popUntil((route) => route.isFirst),
                  onSignIn: () =>
                      Navigator.of(context).popUntil((route) => route.isFirst),
                ),
              ),
            );
          },
        ),
      ),
    );
  }

  /// Membuka lupa kata sandi melalui callback lead atau layar auth mandiri.
  void _openForgotPassword() {
    final callback = widget.onForgotPassword;
    if (callback != null) {
      callback();
      return;
    }
    final repository = widget.authRepository;
    if (repository == null) return;
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (routeContext) => ForgotPasswordScreen(
          repository: repository,
          onBack: () => Navigator.of(routeContext).maybePop(),
          onSignIn: () =>
              Navigator.of(context).popUntil((route) => route.isFirst),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final error = controller.authError;
    final loading = controller.authStatus == AuthStatus.loading;
    return Scaffold(
      backgroundColor: tokens.background,
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(28, 48, 28, 28),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              const Align(
                alignment: Alignment.centerLeft,
                child: CortexMark(size: 72),
              ),
              const SizedBox(height: 20),
              Text(
                'Cortex',
                style: TextStyle(
                  fontSize: 44,
                  height: 1.05,
                  fontWeight: FontWeight.w700,
                  letterSpacing: -0.6,
                  color: tokens.ink,
                ),
              ),
              Text(
                'Research',
                style: TextStyle(
                  fontSize: 44,
                  height: 1.05,
                  fontWeight: FontWeight.w700,
                  letterSpacing: -0.6,
                  color: tokens.copper,
                ),
              ),
              const SizedBox(height: 16),
              Text(
                "Sign in to see today's papers and read your reports.",
                style: TextStyle(fontSize: 15, height: 1.5, color: tokens.ink2),
              ),
              const SizedBox(height: 40),
              AppTextField(
                key: const ValueKey('email-field'),
                label: 'Email',
                controller: _email,
                keyboardType: TextInputType.emailAddress,
                textInputAction: TextInputAction.next,
              ),
              const SizedBox(height: 18),
              AppTextField(
                key: const ValueKey('password-field'),
                label: 'Password',
                controller: _password,
                obscureText: true,
                textInputAction: TextInputAction.done,
                onSubmitted: (_) => _submit(),
              ),
              const SizedBox(height: 6),
              Align(
                alignment: Alignment.centerRight,
                child: AppTextLink(
                  label: 'Forgot password?',
                  onPressed: _openForgotPassword,
                ),
              ),
              const SizedBox(height: 10),
              AppPrimaryButton(
                key: const ValueKey('sign-in'),
                label: 'Sign in',
                expand: true,
                loading: loading,
                onPressed: _submit,
              ),
              if (error != null) ...<Widget>[
                const SizedBox(height: 16),
                KeyedSubtree(
                  key: const ValueKey('login-error'),
                  child: AppStatusBanner(
                    message: error,
                    tone: AppStatusTone.error,
                  ),
                ),
              ],
              const SizedBox(height: 24),
              if (widget.allowRegistration)
                Wrap(
                  alignment: WrapAlignment.center,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: <Widget>[
                    Text(
                      'No account yet?',
                      style: TextStyle(fontSize: 13, color: tokens.inkSoft),
                    ),
                    AppTextLink(
                      label: 'Create account',
                      onPressed: _openCreateAccount,
                    ),
                  ],
                ),
            ],
          ),
        ),
      ),
    );
  }
}
