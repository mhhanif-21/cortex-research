// Menyediakan fake repository dan helper pump untuk pengujian layar Auth.
// Fake hanya hidup di pengujian dan tidak dipakai oleh komposisi produksi.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/theme/app_theme.dart';
import 'package:cortex_research_client/features/auth/auth_repository.dart';
import 'package:cortex_research_client/features/onboarding/onboarding_controller.dart';

/// Memompa satu widget auth dengan tema gelap.
Future<void> pumpAuthScreen(WidgetTester tester, Widget child) async {
  await tester.pumpWidget(MaterialApp(theme: AppTheme.dark, home: child));
  await tester.pumpAndSettle();
}

/// Mengisi kredensial masuk pada layar SignIn.
Future<void> enterSignInCredentials(WidgetTester tester) async {
  await tester.enterText(
    find.byKey(const ValueKey('email-field')),
    'user@example.com',
  );
  await tester.enterText(
    find.byKey(const ValueKey('password-field')),
    'secret123',
  );
}

/// Mengisi formulir pendaftaran lengkap dan menyetujui ketentuan.
Future<void> completeSignUpForm(WidgetTester tester) async {
  await tester.enterText(
    find.byKey(const ValueKey('signup-email-field')),
    'user@example.com',
  );
  await tester.enterText(
    find.byKey(const ValueKey('signup-password-field')),
    'secret123',
  );
  await tester.tap(find.byKey(const ValueKey('signup-terms')));
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(const ValueKey('signup-submit')));
  await tester.pumpAndSettle();
}

/// Mengisi formulir ubah kata sandi dengan nilai valid.
Future<void> fillChangePasswordForm(WidgetTester tester) async {
  await tester.enterText(
    find.byKey(const ValueKey('change-current-field')),
    'oldpass123',
  );
  await tester.enterText(
    find.byKey(const ValueKey('change-new-field')),
    'newpass123',
  );
  await tester.enterText(
    find.byKey(const ValueKey('change-confirm-field')),
    'newpass123',
  );
}

/// Repository auth uji yang mencatat pemanggilan dan mengembalikan hasil tetap.
class FakeAuthRepository implements AuthRepository {
  /// Membuat fake dengan hasil yang dapat dikonfigurasi per operasi.
  FakeAuthRepository({
    this.signUpResult = const AuthResult.success(),
    this.resendResult = const AuthResult.success(),
    this.resetResult = const AuthResult.success(),
    this.changeResult = const AuthResult.success(),
  });

  final AuthResult signUpResult;
  final AuthResult resendResult;
  final AuthResult resetResult;
  final AuthResult changeResult;
  int signUpCalls = 0;
  int resendCalls = 0;
  int resetCalls = 0;
  int changeCalls = 0;
  String? lastEmail;
  String? lastCurrent;
  String? lastNew;

  @override
  Future<AuthResult> signUp({
    required String email,
    required String password,
  }) async {
    signUpCalls += 1;
    lastEmail = email;
    return signUpResult;
  }

  @override
  Future<AuthResult> resendVerification({required String email}) async {
    resendCalls += 1;
    lastEmail = email;
    return resendResult;
  }

  @override
  Future<AuthResult> requestPasswordReset({required String email}) async {
    resetCalls += 1;
    lastEmail = email;
    return resetResult;
  }

  @override
  Future<AuthResult> changePassword({
    required String currentPassword,
    required String newPassword,
  }) async {
    changeCalls += 1;
    lastCurrent = currentPassword;
    lastNew = newPassword;
    return changeResult;
  }
}

/// Repository onboarding uji yang mengembalikan hasil login tetap.
class FakeOnboardingRepository implements OnboardingRepository {
  /// Membuat fake yang selalu mengembalikan satu hasil login.
  FakeOnboardingRepository(this.result);

  final LoginResult result;

  @override
  Future<LoginResult> signIn({
    required String email,
    required String password,
  }) async => result;

  @override
  Future<LoginResult> restoreSession() async =>
      const LoginResult.sessionExpired();
}
