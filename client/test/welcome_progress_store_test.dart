// Memverifikasi penyimpanan progres wizard onboarding per akun.
// Skenario mencakup isolasi akun, persistensi, dan kegagalan baca yang aman.

import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/features/onboarding/welcome_progress_store.dart';

class _MemoryKeyValueStore implements WelcomeProgressKeyValueStore {
  final Map<String, String> values = <String, String>{};
  bool failReads = false;

  @override
  Future<String?> read(String key) async {
    if (failReads) throw StateError('read failure');
    return values[key];
  }

  @override
  Future<void> write(String key, String value) async {
    values[key] = value;
  }
}

void main() {
  test('progress is isolated per account and persists', () async {
    final storage = _MemoryKeyValueStore();
    final store = FlutterSecureWelcomeProgressStore(storage: storage);

    expect(await store.isCompleted('account-a'), isFalse);
    expect(await store.isCompleted('account-b'), isFalse);

    await store.markCompleted('account-a');

    expect(await store.isCompleted('account-a'), isTrue);
    expect(await store.isCompleted('account-b'), isFalse);
  });

  test('blank account id never completes or stores progress', () async {
    final storage = _MemoryKeyValueStore();
    final store = FlutterSecureWelcomeProgressStore(storage: storage);

    await store.markCompleted('   ');

    expect(await store.isCompleted('   '), isFalse);
    expect(storage.values, isEmpty);
  });

  test('read failure stays incomplete without marking completion', () async {
    final storage = _MemoryKeyValueStore()..failReads = true;
    final store = FlutterSecureWelcomeProgressStore(storage: storage);

    expect(await store.isCompleted('account-a'), isFalse);
    expect(storage.values, isEmpty);
  });
}
