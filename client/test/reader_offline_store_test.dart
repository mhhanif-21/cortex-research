// Memverifikasi cache report offline: isolasi per akun, penolakan id tidak aman,
// dan penulisan cache nyata oleh CoreReaderRepository setelah muat remote sukses.

import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/features/reader/core_reader_repository.dart';
import 'package:cortex_research_client/features/reader/reader_models.dart';
import 'package:cortex_research_client/features/reader/reader_offline_store.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_models.dart';

import 'support/fake_core_api_client.dart';
import 'support/fake_report_pipeline_api.dart';

const _reportId = '33333333-3333-3333-3333-333333333333';
const _accountId = 'account-1';

class _MemoryFileStore implements ReaderCacheFileStore {
  final Map<String, String> files = <String, String>{};

  @override
  Future<String?> read(String name) async => files[name];

  @override
  Future<void> write(String name, String content) async {
    files[name] = content;
  }

  @override
  Future<void> delete(String name) async {
    files.remove(name);
  }
}

CachedReaderReport _cachedReport({String reportId = _reportId}) =>
    CachedReaderReport(
      reportId: reportId,
      paperId: 'paper-1',
      pipelineVersion: proseSummaryV1,
      markdownContent: '# Cached title\n\nCached body.',
      formatLabel: 'Prose Summary',
      htmlContent: '<p>body</p>',
      signal: const <String, Object?>{'category': 'cs.IR'},
      rating: 7,
      generatedAt: DateTime.utc(2026, 8, 31),
      savedAt: DateTime.utc(2026, 10, 19),
    );

ReportArtifactRead _artifact() => ReportArtifactRead(
  reportId: _reportId,
  paperId: 'paper-1',
  pipelineVersion: proseSummaryV1,
  formatLabel: 'Prose Summary',
  markdownContent: '# Live title\n\nLive body.',
  htmlContent: '<p>body</p>',
  signal: const <String, Object?>{},
  rating: 7,
  generatedAt: DateTime.utc(2026, 8, 31),
);

ApiRequestMetadata _metadata({String? idempotencyKey}) => ApiRequestMetadata(
  correlationId: '55555555-5555-5555-5555-555555555555',
  idempotencyKey: idempotencyKey,
);

void main() {
  test(
    'file cache isolates reports per account and deletes on demand',
    () async {
      final store = FileReaderCacheStore(fileStore: _MemoryFileStore());
      await store.write(
        accountId: _accountId,
        reportId: _reportId,
        report: _cachedReport(),
      );

      final read = await store.read(accountId: _accountId, reportId: _reportId);
      expect(read?.markdownContent, contains('Cached body.'));
      expect(read?.rating, 7);
      expect(
        await store.read(accountId: 'account-2', reportId: _reportId),
        isNull,
      );

      await store.delete(accountId: _accountId, reportId: _reportId);
      expect(
        await store.read(accountId: _accountId, reportId: _reportId),
        isNull,
      );
    },
  );

  test('file cache rejects unsafe identifiers and corrupt payloads', () async {
    final fileStore = _MemoryFileStore();
    final store = FileReaderCacheStore(fileStore: fileStore);

    await store.write(
      accountId: '../escape',
      reportId: _reportId,
      report: _cachedReport(),
    );
    await store.write(
      accountId: _accountId,
      reportId: 'nested/report',
      report: _cachedReport(),
    );
    expect(fileStore.files, isEmpty);
    expect(
      await store.read(accountId: '../escape', reportId: _reportId),
      isNull,
    );

    fileStore.files['$_accountId/$_reportId.json'] = '{not json';
    expect(
      await store.read(accountId: _accountId, reportId: _reportId),
      isNull,
    );
  });

  test('core reader caches the loaded artifact and serves it back', () async {
    final api = FakeReportPipelineApi(
      reportHandler: (reportId, metadata) async =>
          ApiResult<ReportArtifactRead>.success(_artifact()),
    );
    final repository = CoreReaderRepository(
      api: api,
      client: FakeCoreApiClient(),
      metadataFactory: _metadata,
      cacheStore: FileReaderCacheStore(fileStore: _MemoryFileStore()),
      accountId: _accountId,
    );

    final remote = await repository.loadRemote(_reportId);
    await Future<void>.delayed(Duration.zero);

    expect(remote.state, ReaderRemoteLoadState.ready);
    final cached = await repository.loadCached(_reportId);
    expect(cached?.title, 'Live title');
    expect(cached?.markdown, contains('Live body.'));
    expect(cached?.rating, 7);
  });

  test('core reader without an account never caches or reads', () async {
    final repository = CoreReaderRepository(
      api: FakeReportPipelineApi(),
      client: FakeCoreApiClient(),
      metadataFactory: _metadata,
      cacheStore: FileReaderCacheStore(fileStore: _MemoryFileStore()),
    );

    expect(await repository.loadCached(_reportId), isNull);
  });
}
