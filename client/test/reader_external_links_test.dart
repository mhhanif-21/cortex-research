/// Memverifikasi tautan Reader membuka boundary Android dan menolak URI tidak aman.
library;

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/features/reader/reader_external_links.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  const channel = MethodChannel('com.cortexresearch.client/reader_links');
  tearDown(
    () => TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(channel, null),
  );
  test(
    'approved public source is opened without authentication metadata',
    () async {
      MethodCall? received;
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
          .setMockMethodCallHandler(channel, (call) async {
            received = call;
            return null;
          });
      var failed = false;
      await AndroidReaderLinkOpener(
        onUnavailable: () => failed = true,
      ).open('https://arxiv.org/abs/2401.00001v1');
      expect(received!.method, 'open');
      expect(received!.arguments, 'https://arxiv.org/abs/2401.00001v1');
      expect(failed, isFalse);
    },
  );
  test('unsafe source and unavailable native handler report failure', () async {
    var failures = 0;
    final opener = AndroidReaderLinkOpener(onUnavailable: () => failures++);
    await opener.open('https://attacker.example/paper');
    await opener.open('https://secret@arxiv.org/abs/2401.00001');
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(
          channel,
          (_) async => throw PlatformException(code: 'LINK_UNAVAILABLE'),
        );
    await opener.open('https://arxiv.org/pdf/2401.00001');
    expect(failures, 3);
  });
}
