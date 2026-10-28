// Memverifikasi redirect privat tanpa meneruskan kredensial Core ke Storage.
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:cortex_research_client/core/api/core_http_transport.dart';
import 'package:cortex_research_client/core/api/reader_asset_loader.dart';
import 'support/session_cache_test_support.dart';

/// Menguji hop eksplisit beserta penolakan tujuan dan respons berantai.
void main() {
  final core = Uri.parse('https://core.example');
  final storage = Uri.parse('https://storage.example');
  final image = core.resolve(
    '/v1/reports/33333333-3333-3333-3333-333333333333/assets/44444444-4444-4444-4444-444444444444',
  );
  const signed =
      'https://storage.example/storage/v1/object/sign/private-report-assets/owner/image.png?token=signed';
  for (final status in [200, 307, 403]) {
    test('Storage status $status preserves the private boundary', () async {
      final auth = await restoredTestSession(
        SessionTestTransport(
          (_) async => const CoreHttpResponse(statusCode: 200),
        ),
      );
      var calls = 0;
      final loader = ReaderAssetLoader(
        baseUri: core,
        storageUri: storage,
        session: auth,
        client: MockClient((request) async {
          calls++;
          expect(request.followRedirects, isFalse);
          if (calls == 1) {
            expect(request.headers['Authorization'], 'Bearer access');
            return http.Response('', 307, headers: {'location': signed});
          }
          expect(request.url.origin, storage.origin);
          expect(
            request.headers.keys.map((key) => key.toLowerCase()),
            isNot(contains(anyOf('authorization', 'cookie', 'apikey'))),
          );
          return http.Response.bytes(
            [1, 2],
            status,
            headers: {'content-type': 'image/png', 'location': signed},
          );
        }),
      );
      addTearDown(loader.close);
      if (status == 200) {
        expect(await loader.load(image), [1, 2]);
      } else {
        await expectLater(loader.load(image), throwsStateError);
      }
      expect(calls, 2);
    });
  }
  for (final target in [
    '',
    signed.replaceFirst('https:', 'http:'),
    signed.replaceFirst('storage.example', 'foreign.example'),
    signed.replaceFirst('storage.example', 'user@storage.example'),
    signed.replaceFirst('/object/sign/', '/object/public/'),
    signed.replaceFirst('?token=signed', ''),
    '$signed#fragment',
  ]) {
    test(
      'invalid Storage location is rejected before download: $target',
      () async {
        final auth = await restoredTestSession(
          SessionTestTransport(
            (_) async => const CoreHttpResponse(statusCode: 200),
          ),
        );
        var calls = 0;
        final loader = ReaderAssetLoader(
          baseUri: core,
          storageUri: storage,
          session: auth,
          client: MockClient((_) async {
            calls++;
            return http.Response('', 307, headers: {'location': target});
          }),
        );
        addTearDown(loader.close);
        await expectLater(loader.load(image), throwsFormatException);
        expect(calls, 1);
      },
    );
  }
}
