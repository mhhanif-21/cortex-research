// Memverifikasi enkripsi, batas cache, berkas rusak, dan kegagalan penyimpanan.

import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/features/reader/reader_cache_cipher.dart';
import 'package:cortex_research_client/features/reader/reader_offline_store.dart';

import 'support/session_cache_test_support.dart';

/// Membuat payload cache dengan waktu eksplisit agar batas TTL terukur.
CachedReaderReport _entry(
  String report,
  DateTime savedAt, {
  String body = 'Private',
}) => CachedReaderReport.fromArtifact(
  artifact: cacheTestArtifact(report, body: body),
  savedAt: savedAt,
);

void main() {
  test(
    'cache excludes ephemeral signed links and non-reader signal metadata',
    () {
      final artifact = cacheTestArtifact(
        'report',
        body:
            'See https://assets.example/image?X-Amz-Signature=secret&X-Amz-Expires=20',
      );
      final cached = CachedReaderReport.fromArtifact(
        artifact: artifact,
        savedAt: DateTime.now(),
      );
      expect(cached.markdownContent, isNot(contains('secret')));
      expect(cached.markdownContent, isNot(contains('X-Amz-')));
      expect(cached.signal.keys, ['category']);
    },
  );

  test('total byte quota evicts an older entry after a new write', () async {
    final files = MemoryReaderCacheFiles();
    final keys = MemoryReaderCacheKeys();
    final initial = isolatedReaderCache(files: files, keys: keys);
    final now = DateTime.now();
    await initial.write(
      accountId: 'a',
      reportId: 'one',
      report: _entry('one', now.subtract(const Duration(minutes: 1))),
    );
    final bytes = files.files['a/one.json']!.length;
    final bounded = isolatedReaderCache(
      files: files,
      keys: keys,
      maxBytes: bytes + 20,
    );
    await bounded.write(
      accountId: 'a',
      reportId: 'two',
      report: _entry('two', now),
    );
    expect(await bounded.read(accountId: 'a', reportId: 'one'), isNull);
    expect(await bounded.read(accountId: 'a', reportId: 'two'), isNotNull);
  });

  test(
    'ciphertext hides report and rejects tampering or cross-account relocation',
    () async {
      final files = MemoryReaderCacheFiles();
      final keys = MemoryReaderCacheKeys();
      final store = isolatedReaderCache(files: files, keys: keys);
      await store.write(
        accountId: 'a',
        reportId: 'report',
        report: _entry('report', DateTime.now()),
      );
      final raw = files.files['a/report.json']!;
      expect(raw, isNot(contains('Private')));
      expect(raw, isNot(contains('markdown_content')));
      expect(keys.keys, contains('a'));
      files.files['b/report.json'] = raw;
      expect(await store.read(accountId: 'b', reportId: 'report'), isNull);
      files.files['a/report.json'] = '${raw.substring(0, raw.length - 4)}AAAA';
      expect(await store.read(accountId: 'a', reportId: 'report'), isNull);
    },
  );

  test(
    'TTL accepts just before seven days and expires at the exact boundary',
    () async {
      var now = DateTime.utc(2026, 10, 21);
      final saved = now;
      final store = isolatedReaderCache(clock: () => now);
      await store.write(
        accountId: 'a',
        reportId: 'report',
        report: _entry('report', saved),
      );
      now = saved
          .add(const Duration(days: 7))
          .subtract(const Duration(microseconds: 1));
      expect(await store.read(accountId: 'a', reportId: 'report'), isNotNull);
      now = now.add(const Duration(microseconds: 1));
      expect(await store.read(accountId: 'a', reportId: 'report'), isNull);
    },
  );

  test(
    'entry quota evicts oldest first and clear-account preserves another account',
    () async {
      final now = DateTime.utc(2026, 10, 21);
      final files = MemoryReaderCacheFiles();
      final keys = MemoryReaderCacheKeys();
      final store = isolatedReaderCache(
        files: files,
        keys: keys,
        clock: () => now,
        maxEntries: 2,
      );
      for (var i = 0; i < 3; i++) {
        await store.write(
          accountId: 'a',
          reportId: 'report-$i',
          report: _entry('report-$i', now.subtract(Duration(minutes: 3 - i))),
        );
      }
      expect(await store.read(accountId: 'a', reportId: 'report-0'), isNull);
      expect(await store.read(accountId: 'a', reportId: 'report-1'), isNotNull);
      await store.write(
        accountId: 'b',
        reportId: 'report',
        report: _entry('report', now),
      );
      await store.clearAccount('a');
      expect(files.files.keys, ['b/report.json']);
      expect(keys.keys.keys, ['b']);
    },
  );

  test(
    'byte quota is inclusive and oversized reports never replace valid data',
    () async {
      final now = DateTime.now();
      final files = MemoryReaderCacheFiles();
      final keys = MemoryReaderCacheKeys();
      final store = isolatedReaderCache(files: files, keys: keys);
      await store.write(
        accountId: 'a',
        reportId: 'one',
        report: _entry('one', now),
      );
      final size = files.files['a/one.json']!.length;
      final bounded = isolatedReaderCache(
        files: files,
        keys: keys,
        maxBytes: size,
      );
      expect(await bounded.read(accountId: 'a', reportId: 'one'), isNotNull);
      await bounded.write(
        accountId: 'a',
        reportId: 'one',
        report: _entry('one', now, body: List.filled(1000, 'large').join()),
      );
      expect(files.files['a/one.json']!.length, size);
    },
  );

  test(
    'full storage keeps old report and corrupt metadata is safely removed',
    () async {
      final files = MemoryReaderCacheFiles();
      final store = isolatedReaderCache(files: files);
      await store.write(
        accountId: 'a',
        reportId: 'report',
        report: _entry('report', DateTime.now()),
      );
      final previous = files.files['a/report.json'];
      files.failWrites = true;
      await store.write(
        accountId: 'a',
        reportId: 'report',
        report: _entry('report', DateTime.now(), body: 'New'),
      );
      expect(files.files['a/report.json'], previous);
      files.files['a/report.json'] = '{"format_label": []}';
      expect(await store.read(accountId: 'a', reportId: 'report'), isNull);
      expect(files.files, isEmpty);
    },
  );

  test(
    'real filesystem atomically replaces ciphertext and cleans interrupted temporary files',
    () async {
      final directory = await Directory.systemTemp.createTemp(
        'cortex-cache-test-',
      );
      addTearDown(() => directory.delete(recursive: true));
      final files = PathProviderReaderCacheFileStore(
        directoryProvider: () async => directory,
      );
      final store = FileReaderCacheStore(
        fileStore: files,
        cipher: ReaderCacheCipher(keyStore: MemoryReaderCacheKeys()),
      );
      await store.write(
        accountId: 'a',
        reportId: 'report',
        report: _entry('report', DateTime.now()),
      );
      await files.write('a/report.json.legacy.tmp', 'Interrupted write');
      await store.write(
        accountId: 'a',
        reportId: 'report',
        report: _entry('report', DateTime.now(), body: 'New'),
      );
      expect(await files.list('a'), ['a/report.json']);
      expect(
        (await store.read(accountId: 'a', reportId: 'report'))?.markdownContent,
        contains('New'),
      );
      await store.clearAccount('a');
      expect(await files.list('a'), isEmpty);
    },
  );
}
