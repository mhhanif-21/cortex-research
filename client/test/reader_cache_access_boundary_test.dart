// Memverifikasi cache tidak melewati penolakan server atau batas akun.

import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/features/library/core_library_repository.dart';
import 'package:cortex_research_client/features/reader/core_reader_repository.dart';
import 'package:cortex_research_client/features/reader/reader_models.dart';
import 'package:cortex_research_client/features/reader/reader_offline_store.dart';
import 'package:cortex_research_client/features/reader/reader_view_model.dart';
import 'package:cortex_research_client/features/reader/report_cache_invalidator.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_api.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_models.dart';

import 'support/fake_core_api_client.dart';
import 'support/fake_report_pipeline_api.dart';
import 'support/session_cache_test_support.dart';

const _report = '33333333-3333-3333-3333-333333333333';

/// Menyediakan metadata tanpa bearer agar cache tetap bebas kredensial.
ApiRequestMetadata _metadata({String? idempotencyKey}) =>
    const ApiRequestMetadata(correlationId: 'cache-boundary');

void main() {
  for (final status in [401, 403, 404, 500, 503]) {
    test('cached report never hides server HTTP $status', () async {
      final store = isolatedReaderCache();
      await store.write(
        accountId: 'a',
        reportId: _report,
        report: CachedReaderReport.fromArtifact(
          artifact: cacheTestArtifact(_report),
          savedAt: DateTime.now().toUtc(),
        ),
      );
      final repository = CoreReaderRepository(
        api: FakeReportPipelineApi(
          reportHandler: (_, _) async => ApiResult<ReportArtifactRead>.failure(
            ApiError.fromStatusCode(status),
          ),
        ),
        client: FakeCoreApiClient(),
        metadataFactory: _metadata,
        cacheStore: store,
        accountId: 'a',
      );
      final model = ReaderViewModel(repository: repository, reportId: _report);
      addTearDown(model.dispose);
      await model.load();
      expect(model.state.report, isNull);
      expect(model.state.syncState, isNot(ReaderSyncState.offline));
      if (status < 500) expect(await repository.loadCached(_report), isNull);
    });
  }

  test(
    'transport offline permits only the active account cached report',
    () async {
      final store = isolatedReaderCache();
      await store.write(
        accountId: 'a',
        reportId: _report,
        report: CachedReaderReport.fromArtifact(
          artifact: cacheTestArtifact(_report),
          savedAt: DateTime.now().toUtc(),
        ),
      );
      for (final account in ['a', 'b']) {
        final model = ReaderViewModel(
          repository: CoreReaderRepository(
            api: FakeReportPipelineApi(
              reportHandler: (_, _) async =>
                  ApiResult<ReportArtifactRead>.failure(ApiError.offline()),
            ),
            client: FakeCoreApiClient(),
            metadataFactory: _metadata,
            cacheStore: store,
            accountId: account,
          ),
          reportId: _report,
        );
        addTearDown(model.dispose);
        await model.load();
        expect(model.state.syncState, ReaderSyncState.offline);
        expect(model.state.report != null, account == 'a');
      }
    },
  );

  test(
    'Library delete invalidates Reader and in-flight artifact cannot resurrect it',
    () async {
      final store = isolatedReaderCache();
      final invalidator = ReportCacheInvalidator(
        store: store,
        accountId: 'a',
        isActive: () => true,
      );
      final response = Completer<ApiResult<ReportArtifactRead>>();
      final started = Completer<void>();
      final reader = CoreReaderRepository(
        api: FakeReportPipelineApi(
          reportHandler: (_, _) {
            started.complete();
            return response.future;
          },
        ),
        client: FakeCoreApiClient(),
        metadataFactory: _metadata,
        accountId: 'a',
        cacheStore: store,
        cacheInvalidator: invalidator,
      );
      final pending = reader.loadRemote(_report);
      await started.future;
      final client = FakeCoreApiClient()
        ..respondWith<Object?>(
          '/v1/reports/$_report',
          ApiResult<Object?>.success(null),
        );
      final library = CoreLibraryRepository(
        api: CoreReportPipelineApi(client: client),
        metadataFactory: _metadata,
        cacheInvalidator: invalidator,
      );
      expect(
        (await library.deleteReport(reportId: _report)).state.name,
        'deleted',
      );
      response.complete(
        ApiResult<ReportArtifactRead>.success(cacheTestArtifact(_report)),
      );
      expect((await pending).state, isNot(ReaderRemoteLoadState.ready));
      expect(await reader.loadCached(_report), isNull);
      expect(await store.read(accountId: 'a', reportId: _report), isNull);
    },
  );

  test(
    'Reader delete removes cached Library card from the same invalidator',
    () async {
      final store = isolatedReaderCache();
      final invalidator = ReportCacheInvalidator(
        store: store,
        accountId: 'a',
        isActive: () => true,
      );
      final client = FakeCoreApiClient()
        ..respondWith<Object?>(
          '/v1/reports?page_size=25&sort=newest&group_by_paper=true',
          ApiResult<Object?>.success({
            'items': [
              {
                'id': _report,
                'paper_id': '11111111-1111-1111-1111-111111111111',
                'status': 'report_ready',
                'summary': '# Report',
                'signal_refs': <String>[],
                'generated_at': '2026-10-21T00:00:00Z',
                'version': 1,
              },
            ],
            'next_cursor': null,
          }),
        )
        ..respondWith<Object?>(
          '/v1/reports/$_report',
          ApiResult<Object?>.success(null),
        );
      final api = CoreReportPipelineApi(client: client);
      final library = CoreLibraryRepository(
        api: api,
        metadataFactory: _metadata,
        cacheInvalidator: invalidator,
      );
      expect((await library.fetchPage()).reports, hasLength(1));
      final reader = CoreReaderRepository(
        api: api,
        client: client,
        metadataFactory: _metadata,
        cacheInvalidator: invalidator,
      );
      expect((await reader.deleteReport(_report)).succeeded, isTrue);
      expect(await library.loadCached(), isEmpty);
    },
  );
}
