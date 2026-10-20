// Memverifikasi layar Auth v2 pada enam kombinasi tema dan perilaku jujur.
// Semua dependensi memakai fake repository/transport uji, bukan data dummy produksi.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/features/auth/auth_repository.dart';
import 'package:cortex_research_client/features/auth/change_password_screen.dart';
import 'package:cortex_research_client/features/auth/email_verified_screen.dart';
import 'package:cortex_research_client/features/auth/forgot_password_screen.dart';
import 'package:cortex_research_client/features/auth/reset_sent_screen.dart';
import 'package:cortex_research_client/features/auth/session_expired_screen.dart';
import 'package:cortex_research_client/features/auth/sign_in_screen.dart';
import 'package:cortex_research_client/features/auth/sign_out_confirm.dart';
import 'package:cortex_research_client/features/auth/sign_up_screen.dart';
import 'package:cortex_research_client/features/auth/verify_email_screen.dart';
import 'package:cortex_research_client/features/auth/verify_expired_screen.dart';
import 'package:cortex_research_client/features/onboarding/onboarding_controller.dart';

import 'support/auth_test_support.dart';
import 'support/theme_conformance.dart';

void main() {
  testWidgets('every auth screen renders on all six theme combinations', (
    tester,
  ) async {
    final repository = FakeAuthRepository();
    final controller = OnboardingController(
      repository: FakeOnboardingRepository(const LoginResult.ready()),
    );
    addTearDown(controller.dispose);

    await pumpForAllThemes(
      tester,
      (context) => SignInScreen(
        controller: controller,
        onAuthenticated: () {},
        authRepository: repository,
      ),
    );
    await pumpForAllThemes(
      tester,
      (context) => SignUpScreen(repository: repository),
    );
    await pumpForAllThemes(
      tester,
      (context) =>
          VerifyEmailScreen(repository: repository, email: 'user@example.com'),
    );
    await pumpForAllThemes(
      tester,
      (context) => VerifyExpiredScreen(
        repository: repository,
        email: 'user@example.com',
      ),
    );
    await pumpForAllThemes(
      tester,
      (context) => EmailVerifiedScreen(onContinue: () {}),
    );
    await pumpForAllThemes(
      tester,
      (context) => ForgotPasswordScreen(repository: repository),
    );
    await pumpForAllThemes(
      tester,
      (context) =>
          ResetSentScreen(email: 'user@example.com', repository: repository),
    );
    await pumpForAllThemes(
      tester,
      (context) => ChangePasswordScreen(repository: repository),
    );
    await pumpForAllThemes(
      tester,
      (context) => SessionExpiredScreen(onSignInAgain: () {}),
    );
  });

  testWidgets('sign in success invokes the authenticated callback', (
    tester,
  ) async {
    var authenticated = false;
    final controller = OnboardingController(
      repository: FakeOnboardingRepository(const LoginResult.ready()),
    );
    addTearDown(controller.dispose);
    await pumpAuthScreen(
      tester,
      SignInScreen(
        controller: controller,
        onAuthenticated: () => authenticated = true,
      ),
    );

    await enterSignInCredentials(tester);
    await tester.tap(find.byKey(const ValueKey('sign-in')));
    await tester.pumpAndSettle();

    expect(authenticated, isTrue);
    expect(find.byKey(const ValueKey('login-error')), findsNothing);
  });

  testWidgets('each failed sign in shows its own safe message', (tester) async {
    final cases = <LoginResult, String>{
      const LoginResult.invalidCredentials(): 'tidak valid',
      const LoginResult.rateLimited(): 'Terlalu banyak percobaan masuk',
      const LoginResult.sessionExpired(): 'Sesi telah berakhir',
      const LoginResult.emailNotVerified(): 'belum diverifikasi',
      const LoginResult.profileNotProvisioned(): 'belum diprovisioning',
    };
    for (final entry in cases.entries) {
      final controller = OnboardingController(
        repository: FakeOnboardingRepository(entry.key),
      );
      await pumpAuthScreen(
        tester,
        SignInScreen(controller: controller, onAuthenticated: () {}),
      );
      await enterSignInCredentials(tester);
      await tester.tap(find.byKey(const ValueKey('sign-in')));
      await tester.pumpAndSettle();

      expect(find.byKey(const ValueKey('login-error')), findsOneWidget);
      expect(find.textContaining(entry.value), findsOneWidget);
      controller.dispose();
    }
  });

  testWidgets('sign in after prior verification opens EmailVerified', (
    tester,
  ) async {
    final controller = OnboardingController(
      repository: FakeOnboardingRepository(const LoginResult.emailVerified()),
    );
    addTearDown(controller.dispose);
    await pumpAuthScreen(
      tester,
      SignInScreen(controller: controller, onAuthenticated: () {}),
    );

    await enterSignInCredentials(tester);
    await tester.tap(find.byKey(const ValueKey('sign-in')));
    await tester.pumpAndSettle();

    expect(find.text('Email confirmed'), findsOneWidget);
  });

  testWidgets('create account and forgot password links are wired', (
    tester,
  ) async {
    var created = false;
    var forgot = false;
    final controller = OnboardingController(
      repository: FakeOnboardingRepository(const LoginResult.ready()),
    );
    addTearDown(controller.dispose);
    await pumpAuthScreen(
      tester,
      SignInScreen(
        controller: controller,
        onAuthenticated: () {},
        onCreateAccount: () => created = true,
        onForgotPassword: () => forgot = true,
      ),
    );

    await tester.ensureVisible(find.text('Create account'));
    await tester.tap(find.text('Create account'));
    await tester.pumpAndSettle();
    expect(created, isTrue);

    await tester.ensureVisible(find.text('Forgot password?'));
    await tester.tap(find.text('Forgot password?'));
    await tester.pumpAndSettle();
    expect(forgot, isTrue);
  });

  testWidgets('sign up verification required forwards the email', (
    tester,
  ) async {
    final repository = FakeAuthRepository(
      signUpResult: const AuthResult.verificationRequired(),
    );
    String? forwarded;
    await pumpAuthScreen(
      tester,
      SignUpScreen(
        repository: repository,
        onVerificationRequired: (email) => forwarded = email,
      ),
    );

    await completeSignUpForm(tester);
    expect(repository.signUpCalls, 1);
    expect(forwarded, 'user@example.com');
  });

  testWidgets('sign up with registered email shows the safe error', (
    tester,
  ) async {
    final repository = FakeAuthRepository(
      signUpResult: const AuthResult.alreadyRegistered(),
    );
    await pumpAuthScreen(tester, SignUpScreen(repository: repository));

    await completeSignUpForm(tester);

    expect(repository.signUpCalls, 1);
    expect(find.textContaining('sudah terdaftar'), findsOneWidget);
  });

  testWidgets('sign up local validation stops before the endpoint', (
    tester,
  ) async {
    final repository = FakeAuthRepository();
    await pumpAuthScreen(tester, SignUpScreen(repository: repository));

    await tester.enterText(
      find.byKey(const ValueKey('signup-email-field')),
      'user@example.com',
    );
    await tester.enterText(
      find.byKey(const ValueKey('signup-password-field')),
      'short',
    );
    await tester.tap(find.byKey(const ValueKey('signup-submit')));
    await tester.pumpAndSettle();

    expect(repository.signUpCalls, 0);
    expect(find.textContaining('minimal 8 karakter'), findsOneWidget);
  });

  testWidgets('resend verification calls the endpoint and reports success', (
    tester,
  ) async {
    final repository = FakeAuthRepository();
    await pumpAuthScreen(
      tester,
      VerifyEmailScreen(repository: repository, email: 'user@example.com'),
    );

    await tester.tap(find.byKey(const ValueKey('verify-resend')));
    await tester.pump();

    expect(repository.resendCalls, 1);
    expect(repository.lastEmail, 'user@example.com');
    expect(find.textContaining('dikirim ulang'), findsOneWidget);

    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('resend failure never claims the link was sent', (tester) async {
    final repository = FakeAuthRepository(
      resendResult: const AuthResult.rateLimited(),
    );
    await pumpAuthScreen(
      tester,
      VerifyEmailScreen(repository: repository, email: 'user@example.com'),
    );

    await tester.tap(find.byKey(const ValueKey('verify-resend')));
    await tester.pumpAndSettle();

    expect(find.textContaining('Terlalu banyak'), findsOneWidget);
    expect(find.textContaining('dikirim ulang'), findsNothing);
  });

  testWidgets('verify expired sends a new link through the endpoint', (
    tester,
  ) async {
    final repository = FakeAuthRepository();
    await pumpAuthScreen(
      tester,
      VerifyExpiredScreen(repository: repository, email: 'user@example.com'),
    );

    await tester.tap(find.byKey(const ValueKey('verify-expired-send')));
    await tester.pumpAndSettle();

    expect(repository.resendCalls, 1);
    expect(find.textContaining('baru telah dikirim'), findsOneWidget);
  });

  testWidgets('forgot password success opens ResetSent', (tester) async {
    final repository = FakeAuthRepository();
    await pumpAuthScreen(tester, ForgotPasswordScreen(repository: repository));

    await tester.enterText(
      find.byKey(const ValueKey('forgot-email-field')),
      'user@example.com',
    );
    await tester.tap(find.byKey(const ValueKey('forgot-submit')));
    await tester.pumpAndSettle();

    expect(repository.resetCalls, 1);
    expect(find.text('Check your email'), findsOneWidget);
  });

  testWidgets('forgot password rejects an invalid email locally', (
    tester,
  ) async {
    final repository = FakeAuthRepository();
    await pumpAuthScreen(tester, ForgotPasswordScreen(repository: repository));

    await tester.enterText(
      find.byKey(const ValueKey('forgot-email-field')),
      'not-an-email',
    );
    await tester.tap(find.byKey(const ValueKey('forgot-submit')));
    await tester.pumpAndSettle();

    expect(repository.resetCalls, 0);
    expect(find.textContaining('Format email'), findsOneWidget);
  });

  testWidgets('forgot password failure shows an error without sent claim', (
    tester,
  ) async {
    final repository = FakeAuthRepository(
      resetResult: const AuthResult.unavailable(),
    );
    await pumpAuthScreen(tester, ForgotPasswordScreen(repository: repository));

    await tester.enterText(
      find.byKey(const ValueKey('forgot-email-field')),
      'user@example.com',
    );
    await tester.tap(find.byKey(const ValueKey('forgot-submit')));
    await tester.pumpAndSettle();

    expect(repository.resetCalls, 1);
    expect(find.byKey(const ValueKey('forgot-error')), findsOneWidget);
    expect(find.text('Check your email'), findsNothing);
  });

  testWidgets('change password success reports the update', (tester) async {
    final repository = FakeAuthRepository();
    await pumpAuthScreen(tester, ChangePasswordScreen(repository: repository));

    await fillChangePasswordForm(tester);
    await tester.tap(find.byKey(const ValueKey('change-submit')));
    await tester.pumpAndSettle();

    expect(repository.changeCalls, 1);
    expect(repository.lastCurrent, 'oldpass123');
    expect(repository.lastNew, 'newpass123');
    expect(find.textContaining('diperbarui'), findsOneWidget);
  });

  testWidgets('change password failure keeps the session and shows an error', (
    tester,
  ) async {
    final repository = FakeAuthRepository(
      changeResult: const AuthResult.unavailable(),
    );
    await pumpAuthScreen(tester, ChangePasswordScreen(repository: repository));

    await fillChangePasswordForm(tester);
    await tester.tap(find.byKey(const ValueKey('change-submit')));
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('change-error')), findsOneWidget);
    expect(find.textContaining('diperbarui'), findsNothing);
  });

  testWidgets('change password mismatch is rejected locally', (tester) async {
    final repository = FakeAuthRepository();
    await pumpAuthScreen(tester, ChangePasswordScreen(repository: repository));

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
      'different9',
    );
    await tester.tap(find.byKey(const ValueKey('change-submit')));
    await tester.pumpAndSettle();

    expect(repository.changeCalls, 0);
    expect(find.textContaining('belum sama'), findsOneWidget);
  });

  testWidgets('sign out confirm dialog cancels and confirms honestly', (
    tester,
  ) async {
    bool? confirmed;
    await pumpAuthScreen(
      tester,
      Builder(
        builder: (context) => Scaffold(
          body: Center(
            child: TextButton(
              key: const ValueKey('open-sign-out'),
              onPressed: () async {
                confirmed = await showSignOutConfirmDialog(context);
              },
              child: const Text('Open'),
            ),
          ),
        ),
      ),
    );

    await tester.tap(find.byKey(const ValueKey('open-sign-out')));
    await tester.pumpAndSettle();
    expect(find.text('Sign out?'), findsOneWidget);
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();
    expect(confirmed, isFalse);

    await tester.tap(find.byKey(const ValueKey('open-sign-out')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Sign out'));
    await tester.pumpAndSettle();
    expect(confirmed, isTrue);
  });
}
