// Memverifikasi loading dan decode gambar memakai codec Flutter nyata.
import 'dart:async';
import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:cortex_research_client/core/api/core_http_transport.dart';
import 'package:cortex_research_client/core/api/reader_asset_loader.dart';
import 'package:cortex_research_client/features/reader/reader_asset_image.dart';
import 'support/session_cache_test_support.dart';

/// Menguji transisi request tertunda, decode berhasil, dan byte rusak.
void main() {
  for (final valid in [true, false]) {
    testWidgets('pending image decodes with valid=$valid', (tester) async {
      final auth = await restoredTestSession(
        SessionTestTransport(
          (_) async => const CoreHttpResponse(statusCode: 200),
        ),
      );
      final response = Completer<http.Response>();
      final uri = Uri.parse(
        'https://core.example/v1/reports/33333333-3333-3333-3333-333333333333/assets/44444444-4444-4444-4444-444444444444',
      );
      final loader = ReaderAssetLoader(
        baseUri: uri,
        session: auth,
        client: MockClient((_) => response.future),
      );
      addTearDown(loader.close);
      await tester.pumpWidget(
        MaterialApp(
          home: ReaderAssetImage(
            uri: uri,
            loader: loader,
            errorBuilder: (_, error, stack) => const Text('Image failed'),
          ),
        ),
      );
      expect(find.text('Loading image…'), findsOneWidget);
      response.complete(
        http.Response.bytes(
          valid
              ? base64Decode(
                  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/iZk9HQAAAABJRU5ErkJggg==',
                )
              : [1, 2, 3],
          200,
          headers: {'content-type': 'image/png'},
        ),
      );
      await tester.pumpAndSettle();
      for (var attempt = 0; attempt < 20; attempt++) {
        await tester.runAsync(
          () => Future<void>.delayed(const Duration(milliseconds: 50)),
        );
        await tester.pump();
        if (find.byType(RawImage).evaluate().isNotEmpty ||
            find.text('Image failed').evaluate().isNotEmpty) {
          break;
        }
      }
      expect(find.text('Image failed'), valid ? findsNothing : findsOneWidget);
      if (valid) expect(find.byType(RawImage), findsOneWidget);
    });
  }
}
