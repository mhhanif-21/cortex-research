// Memverifikasi protokol PKCE, callback satu kali, cold start, dan form reset.

import 'dart:async';
import 'dart:convert';

import 'package:crypto/crypto.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/core/api/core_http_transport.dart';
import 'package:cortex_research_client/core/auth/auth_recovery_link_receiver.dart';
import 'package:cortex_research_client/core/auth/password_recovery.dart';
import 'package:cortex_research_client/core/auth/supabase_auth.dart';
import 'package:cortex_research_client/features/auth/recovery_password_screen.dart';

import 'support/session_cache_test_support.dart';

/// Mengembalikan callback yang sesuai intent filter Android.
Uri _callback([String code = 'single-use-code']) => PasswordRecoveryController
    .callbackUri
    .replace(queryParameters: {'code': code});

/// Membuat auth signed-out dengan protokol recovery tanpa menyentuh layanan luar.
SupabaseAuthSessionManager _auth(SessionTestTransport transport) =>
    SupabaseAuthSessionManager(
      anonKey: 'public',
      transport: transport,
      store: MemoryAuthSessionStore(),
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test(
    'signed-out recovery sends s256 challenge and exchanges code without signing in',
    () async {
      final transport = SessionTestTransport(
        (request) async => request.path.contains('grant_type=pkce')
            ? sessionResponse('account-a', token: 'recovery-access')
            : const CoreHttpResponse(statusCode: 200),
      );
      final auth = _auth(transport);
      final store = MemoryRecoveryRequests();
      final recovery = PasswordRecoveryController(auth: auth, store: store);
      expect(
        await recovery.request('owner@example.invalid'),
        AuthOperationStatus.success,
      );
      final verifier = recoveryVerifier(store);
      final request = transport.requests.first;
      expect(
        Uri.parse(request.path).queryParameters['redirect_to'],
        PasswordRecoveryController.callbackUri.toString(),
      );
      expect((request.body as Map)['code_challenge_method'], 's256');
      expect(
        (request.body as Map)['code_challenge'],
        base64UrlEncode(
          sha256.convert(ascii.encode(verifier)).bytes,
        ).replaceAll('=', ''),
      );
      expect(await recovery.accept(_callback()), isTrue);
      expect(recovery.isReady, isTrue);
      expect(auth.isSignedIn, isFalse);
      expect(transport.requests.last.body, {
        'auth_code': 'single-use-code',
        'code_verifier': verifier,
      });
      expect(store.value, isNull);
      expect(await recovery.accept(_callback()), isFalse);
      expect(
        await recovery.complete('new-password123'),
        AuthOperationStatus.success,
      );
      expect(
        transport.requests.last.headers['Authorization'],
        'Bearer recovery-access',
      );
      expect(transport.requests.last.body, {'password': 'new-password123'});
      expect(recovery.isReady, isFalse);
      expect(auth.session, isNull);
    },
  );

  test(
    'cold start consumes securely persisted verifier from the same device',
    () async {
      final store = MemoryRecoveryRequests();
      final transport = SessionTestTransport(
        (request) async => request.path.contains('pkce')
            ? sessionResponse('account-a')
            : const CoreHttpResponse(statusCode: 200),
      );
      await PasswordRecoveryController(
        auth: _auth(transport),
        store: store,
      ).request('owner@example.invalid');
      final restarted = PasswordRecoveryController(
        auth: _auth(transport),
        store: store,
      );
      expect(await restarted.accept(_callback()), isTrue);
    },
  );

  for (final address in [
    'https://foreign.example/recovery?code=x',
    'com.cortexresearch.client://other/recovery?code=x',
    'com.cortexresearch.client://auth/wrong?code=x',
    'com.cortexresearch.client://auth/recovery#access_token=foreign',
    'com.cortexresearch.client://auth/recovery?code=one&code=two',
    'com.cortexresearch.client://auth/recovery?error=expired&code=x',
  ]) {
    test('invalid callback cannot consume verifier: $address', () async {
      final store = MemoryRecoveryRequests();
      final transport = SessionTestTransport(
        (_) async => const CoreHttpResponse(statusCode: 200),
      );
      final recovery = PasswordRecoveryController(
        auth: _auth(transport),
        store: store,
      );
      await recovery.request('owner@example.invalid');
      final before = store.value;
      expect(await recovery.accept(Uri.parse(address)), isFalse);
      expect(store.value, before);
      expect(transport.requests, hasLength(1));
    });
  }

  test(
    'expired local request and rejected provider code never open recovery',
    () async {
      var now = DateTime.utc(2026, 10, 21);
      final store = MemoryRecoveryRequests();
      final transport = SessionTestTransport(
        (request) async => CoreHttpResponse(
          statusCode: request.path.contains('pkce') ? 400 : 200,
        ),
      );
      final recovery = PasswordRecoveryController(
        auth: _auth(transport),
        store: store,
        clock: () => now,
      );
      await recovery.request('owner@example.invalid');
      now = now.add(const Duration(hours: 1));
      expect(await recovery.accept(_callback()), isFalse);
      expect(store.value, isNull);
      await recovery.request('owner@example.invalid');
      expect(
        await recovery.accept(_callback('expired-provider-code')),
        isFalse,
      );
      expect(recovery.isReady, isFalse);
    },
  );

  test(
    'logout cancellation rejects a code exchange completed afterward',
    () async {
      final exchange = Completer<CoreHttpResponse>();
      final transport = SessionTestTransport(
        (request) async => request.path.contains('pkce')
            ? exchange.future
            : const CoreHttpResponse(statusCode: 200),
      );
      final recovery = PasswordRecoveryController(
        auth: _auth(transport),
        store: MemoryRecoveryRequests(),
      );
      await recovery.request('owner@example.invalid');
      final pending = recovery.accept(_callback());
      await Future<void>.delayed(Duration.zero);
      await recovery.cancel();
      exchange.complete(sessionResponse('account-a'));
      expect(await pending, isFalse);
      expect(recovery.isReady, isFalse);
    },
  );

  test(
    'native channel delivers cold and warm callbacks without duplication',
    () async {
      const channel = MethodChannel('cortex-test/auth-links');
      final messenger =
          TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
      messenger.setMockMethodCallHandler(
        channel,
        (_) async => _callback('cold').toString(),
      );
      final receiver = AuthRecoveryLinkReceiver(channel: channel);
      addTearDown(() {
        receiver.dispose();
        messenger.setMockMethodCallHandler(channel, null);
      });
      final links = <Uri>[];
      await receiver.start((uri) async => links.add(uri));
      await messenger.handlePlatformMessage(
        channel.name,
        const StandardMethodCodec().encodeMethodCall(
          MethodCall('onLink', _callback('warm').toString()),
        ),
        (_) {},
      );
      expect(links.map((uri) => uri.queryParameters['code']), ['cold', 'warm']);
    },
  );

  testWidgets(
    'recovery form updates password without asking for the old password',
    (tester) async {
      final transport = SessionTestTransport(
        (request) async => request.path.contains('pkce')
            ? sessionResponse('account-a')
            : const CoreHttpResponse(statusCode: 200),
      );
      final recovery = PasswordRecoveryController(
        auth: _auth(transport),
        store: MemoryRecoveryRequests(),
      );
      await recovery.request('owner@example.invalid');
      await recovery.accept(_callback());
      await tester.pumpWidget(
        MaterialApp(
          home: RecoveryPasswordScreen(
            controller: recovery,
            accepted: true,
            onSignIn: () {},
          ),
        ),
      );
      expect(find.text('Current password'), findsNothing);
      await tester.enterText(
        find.byKey(const ValueKey('recovery-password')),
        'new-password123',
      );
      await tester.enterText(
        find.byKey(const ValueKey('recovery-confirmation')),
        'new-password123',
      );
      await tester.tap(find.byKey(const ValueKey('recovery-submit')));
      await tester.pumpAndSettle();
      expect(
        find.text('Password updated. Sign in to continue.'),
        findsOneWidget,
      );
    },
  );
}
