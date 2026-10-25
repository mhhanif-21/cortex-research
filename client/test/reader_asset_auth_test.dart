// Memverifikasi bearer gambar terkini, batas retry, dan larangan redirect privat.

import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:cortex_research_client/core/api/core_http_transport.dart';
import 'package:cortex_research_client/core/api/reader_asset_loader.dart';

import 'support/session_cache_test_support.dart';

final _base = Uri.parse('https://core.example/');
final _image = _base.resolve(
  '/v1/reports/33333333-3333-3333-3333-333333333333/assets/44444444-4444-4444-4444-444444444444',
);

/// Mempertahankan request asli agar pembatalan deadline dapat diverifikasi.
class _AbortAwareClient extends http.BaseClient {
  final aborted = Completer<void>();

  /// Menunggu pembatalan tanpa mengembalikan respons sebelum tenggat.
  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) async {
    await (request as http.AbortableRequest).abortTrigger;
    aborted.complete();
    throw http.RequestAbortedException(request.url);
  }
}

void main() {
  test(
    'deadline aborts the actual image request without logging out',
    () async {
      final auth = await restoredTestSession(
        SessionTestTransport(
          (_) async => const CoreHttpResponse(statusCode: 200),
        ),
      );
      final client = _AbortAwareClient();
      final loader = ReaderAssetLoader(
        baseUri: _base,
        session: auth,
        timeout: const Duration(milliseconds: 10),
        client: client,
      );
      addTearDown(loader.close);
      await expectLater(
        loader.load(_image),
        throwsA(
          anyOf(isA<TimeoutException>(), isA<http.RequestAbortedException>()),
        ),
      );
      await client.aborted.future;
      expect(auth.isSignedIn, isTrue);
    },
  );

  test(
    'image uses latest bearer after report request refreshed the same account',
    () async {
      final auth = await restoredTestSession(
        SessionTestTransport(
          (_) async => sessionResponse('account-a', token: 'new-access'),
        ),
      );
      final tokens = <String?>[];
      final loader = ReaderAssetLoader(
        baseUri: _base,
        session: auth,
        client: MockClient((request) async {
          tokens.add(request.headers['Authorization']);
          expect(request.followRedirects, isFalse);
          return http.Response.bytes(
            [1, 2, 3],
            200,
            headers: {'content-type': 'image/png'},
          );
        }),
      );
      addTearDown(loader.close);
      await auth.refresh();
      expect(await loader.load(_image), [1, 2, 3]);
      expect(tokens, ['Bearer new-access']);
    },
  );

  test(
    'image refresh retries once and repeated denial leaves text session usable',
    () async {
      final transport = SessionTestTransport(
        (_) async => sessionResponse('account-a', token: 'new'),
      );
      final auth = await restoredTestSession(transport);
      final tokens = <String?>[];
      final loader = ReaderAssetLoader(
        baseUri: _base,
        session: auth,
        client: MockClient((request) async {
          tokens.add(request.headers['Authorization']);
          return http.Response('', 401);
        }),
      );
      addTearDown(loader.close);
      await expectLater(loader.load(_image), throwsStateError);
      expect(tokens, ['Bearer access', 'Bearer new']);
      expect(transport.requests, hasLength(1));
      expect(auth.isSignedIn, isTrue);
    },
  );

  test('first denied image succeeds after token refresh', () async {
    final auth = await restoredTestSession(
      SessionTestTransport(
        (_) async => sessionResponse('account-a', token: 'new'),
      ),
    );
    var calls = 0;
    final loader = ReaderAssetLoader(
      baseUri: _base,
      session: auth,
      client: MockClient(
        (_) async => ++calls == 1
            ? http.Response('', 401)
            : http.Response.bytes(
                [1],
                200,
                headers: {'content-type': 'image/png'},
              ),
      ),
    );
    addTearDown(loader.close);
    expect(await loader.load(_image), [1]);
    expect(calls, 2);
  });

  test(
    'redirect stays closed and foreign origin receives no private headers',
    () async {
      final auth = await restoredTestSession(
        SessionTestTransport(
          (_) async => const CoreHttpResponse(statusCode: 200),
        ),
      );
      final requests = <http.Request>[];
      final loader = ReaderAssetLoader(
        baseUri: _base,
        session: auth,
        client: MockClient((request) async {
          requests.add(request);
          expect(request.followRedirects, isFalse);
          return http.Response(
            '',
            302,
            headers: {'location': 'https://foreign.example/image'},
          );
        }),
      );
      addTearDown(loader.close);
      await expectLater(loader.load(_image), throwsStateError);
      await expectLater(
        loader.load(Uri.parse('https://foreign.example${_image.path}')),
        throwsFormatException,
      );
      expect(requests, hasLength(1));
      expect(requests.single.url.origin, _base.origin);
    },
  );

  test(
    'account switch rejects image response and prevents old loader request',
    () async {
      final auth = await restoredTestSession(
        SessionTestTransport((_) async => sessionResponse('account-b')),
      );
      final response = Completer<http.Response>();
      final started = Completer<void>();
      var calls = 0;
      final loader = ReaderAssetLoader(
        baseUri: _base,
        session: auth,
        client: MockClient((_) {
          calls++;
          started.complete();
          return response.future;
        }),
      );
      addTearDown(loader.close);
      final pending = loader.load(_image);
      final rejected = expectLater(pending, throwsStateError);
      await started.future;
      await auth.signOut();
      await auth.signIn(email: 'b@example.invalid', password: 'test-password');
      response.complete(
        http.Response.bytes([1], 200, headers: {'content-type': 'image/png'}),
      );
      await rejected;
      await expectLater(loader.load(_image), throwsStateError);
      expect(calls, 1);
    },
  );

  test('streamed oversize and non-image payloads are rejected', () async {
    final auth = await restoredTestSession(
      SessionTestTransport(
        (_) async => const CoreHttpResponse(statusCode: 200),
      ),
    );
    for (final type in ['image/png', 'text/html']) {
      final loader = ReaderAssetLoader(
        baseUri: _base,
        session: auth,
        maxBytes: 2,
        client: MockClient.streaming(
          (_, _) async => http.StreamedResponse(
            Stream.value([1, 2, 3]),
            200,
            headers: {'content-type': type},
          ),
        ),
      );
      addTearDown(loader.close);
      await expectLater(loader.load(_image), throwsFormatException);
    }
  });
}
