// Mendelegasikan layar masuk lama ke layar SignIn fitur auth.
// Kontrak rute lama dipertahankan agar composition produksi tetap memakai kelas ini.

import 'package:flutter/material.dart';

import '../auth/auth_repository.dart';
import '../auth/sign_in_screen.dart';
import 'onboarding_controller.dart';

/// Layar entri email dan kata sandi yang didelegasikan ke [SignInScreen].
class OnboardingScreen extends StatelessWidget {
  /// Membuat layar masuk dengan controller dan aksi lanjutan opsional.
  const OnboardingScreen({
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
  Widget build(BuildContext context) {
    return SignInScreen(
      controller: controller,
      onAuthenticated: onAuthenticated,
      authRepository: authRepository,
      allowRegistration: allowRegistration,
      onCreateAccount: onCreateAccount,
      onForgotPassword: onForgotPassword,
    );
  }
}
