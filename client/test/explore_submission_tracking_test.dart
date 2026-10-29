// Memverifikasi retry Explore dan penolakan respons tanpa identitas tracking.
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter/material.dart';
import 'package:cortex_research_client/features/explore/explore_screen.dart';
import 'package:cortex_research_client/features/explore/explore_view_model.dart';
import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/features/explore/core_explore_repository.dart';
import 'support/fake_core_api_client.dart';

/// Menjalankan repository production dengan respons jaringan yang dikendalikan.
void main() {
  testWidgets('generate error Retry submits again without a second search', (
    tester,
  ) async {
    final api = FakeCoreApiClient();
    final repo = CoreExploreRepository(
      client: api,
      metadataFactory: ({idempotencyKey}) => ApiRequestMetadata(
        correlationId: 'test',
        idempotencyKey: idempotencyKey,
      ),
    );
    final vm = ExploreViewModel(repository: repo);
    addTearDown(vm.dispose);
    api.respondWith(
      '/v1/custom-search',
      ApiResult<Object?>.success({
        'session_id': 'session',
        'category_key': 'cs.SE',
        'category_name': 'Software Engineering',
        'candidates': [
          {
            'candidate_id': 'candidate',
            'arxiv_id': '2610.00001',
            'revision': 'v1',
            'title': 'Paper',
            'authors': ['Author'],
            'abstract_en': 'Abstract',
            'published_at': '2026-10-28T00:00:00Z',
            'source_url': 'https://arxiv.org/abs/2610.00001',
            'search_rank': 1,
          },
        ],
        'total_found': 1,
        'total_excluded': 0,
        'total_no_html': 0,
      }),
    );
    await vm.search(categoryKey: 'cs.SE', maxResults: 1);
    vm.toggleCandidate('candidate');
    api.respondWith(
      '/v1/custom-search/session/generate',
      ApiResult<Object?>.failure(ApiError.fromStatusCode(429)),
    );
    await vm.generateSelected();
    await tester.pumpWidget(MaterialApp(home: ExploreScreen(viewModel: vm)));
    await tester.pumpAndSettle();
    api.respondWith(
      '/v1/custom-search/session/generate',
      ApiResult<Object?>.success({
        'generated_count': 1,
        'skipped_count': 0,
        'generated_papers': [
          {'paper_id': 'paper', 'job_id': 'job', 'title': 'Paper'},
        ],
      }),
    );
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(api.requests.where((r) => r.path == '/v1/custom-search').length, 1);
    expect(api.requests.where((r) => r.path.endsWith('/generate')).length, 2);
    expect(find.text('View progress'), findsOneWidget);
  });
  test(
    'retry retains idempotency and incomplete success is rejected',
    () async {
      final api = FakeCoreApiClient();
      final repo = CoreExploreRepository(
        client: api,
        metadataFactory: ({idempotencyKey}) => ApiRequestMetadata(
          correlationId: 'test',
          idempotencyKey: idempotencyKey,
        ),
      );
      const path = '/v1/custom-search/session/generate';
      api.respondWith(
        path,
        ApiResult<Object?>.failure(ApiError.fromStatusCode(429)),
      );
      await expectLater(
        repo.generate(
          sessionId: 'session',
          candidateIds: ['b', 'a'],
          pipelineVersion: 'prose_summary_v1',
        ),
        throwsA(isA<ExploreRepositoryError>()),
      );
      final first = api.requests.last.headers['X-Idempotency-Key'];
      expect(first, isNotNull);
      api.respondWith(
        path,
        ApiResult<Object?>.success({
          'generated_count': 1,
          'generated_papers': [],
        }),
      );
      await expectLater(
        repo.generate(
          sessionId: 'session',
          candidateIds: ['a', 'b'],
          pipelineVersion: 'prose_summary_v1',
        ),
        throwsA(isA<ExploreRepositoryError>()),
      );
      expect(api.requests.last.headers['X-Idempotency-Key'], first);
      api.respondWith(
        path,
        ApiResult<Object?>.success({
          'generated_count': 1,
          'generated_papers': [
            {'paper_id': 'paper', 'job_id': 'job', 'title': 'Paper'},
          ],
        }),
      );
      final result = await repo.generate(
        sessionId: 'session',
        candidateIds: ['a', 'b'],
        pipelineVersion: 'prose_summary_v1',
      );
      expect(result.generatedPapers.single.jobId, 'job');
    },
  );
}
