import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/core/api/api_models.dart';
import 'support/fake_core_api_client.dart';
import 'package:cortex_research_client/features/explore/core_explore_repository.dart';
import 'package:cortex_research_client/features/explore/explore_models.dart';
import 'package:cortex_research_client/features/explore/explore_screen.dart';
import 'package:cortex_research_client/features/explore/explore_view_model.dart';

void main() {
  group('ExploreViewModel', () {
    late FakeCoreApiClient apiClient;
    late CoreExploreRepository repository;
    late ExploreViewModel viewModel;

    setUp(() {
      apiClient = FakeCoreApiClient();
      repository = CoreExploreRepository(
        client: apiClient,
        metadataFactory: ({idempotencyKey}) => ApiRequestMetadata(
          correlationId: 'corr-1',
          idempotencyKey: idempotencyKey,
        ),
      );
      viewModel = ExploreViewModel(repository: repository);
    });

    test('initial state', () {
      expect(viewModel.state, ExploreScreenState.initial);
      expect(viewModel.selectedCount, 0);
      expect(viewModel.searchResult, isNull);
    });

    test('search success with candidates', () async {
      apiClient.respondWith(
        '/v1/custom-search',
        ApiResult.success(<String, Object?>{
          'session_id': 'sess-123',
          'category_key': 'machine-learning',
          'category_name': 'Machine Learning',
          'candidates': <Map<String, Object?>>[
            <String, Object?>{
              'candidate_id': 'cand-1',
              'arxiv_id': '2501.00001',
              'revision': 'v1',
              'title': 'Test Paper 1',
              'authors': <String>['Author A'],
              'abstract_en': 'Abstract text 1',
              'published_at': '2026-09-01T00:00:00Z',
              'source_url': 'https://arxiv.org/abs/2501.00001',
              'search_rank': 1,
            },
          ],
          'total_found': 5,
          'total_excluded': 2,
          'total_no_html': 2,
        }),
      );

      await viewModel.search(categoryKey: 'machine-learning', maxResults: 5);

      expect(viewModel.state, ExploreScreenState.results);
      expect(viewModel.searchResult, isNotNull);
      expect(viewModel.searchResult!.candidates.length, 1);
      expect(viewModel.searchResult!.candidates.first.title, 'Test Paper 1');
      expect(viewModel.lastCategoryKey, 'machine-learning');
      expect(viewModel.lastMaxResults, 5);
    });

    test('search success with empty candidates', () async {
      apiClient.respondWith(
        '/v1/custom-search',
        ApiResult.success(<String, Object?>{
          'session_id': 'sess-456',
          'category_key': 'ai',
          'category_name': 'Artificial Intelligence',
          'candidates': <Map<String, Object?>>[],
          'total_found': 10,
          'total_excluded': 10,
          'total_no_html': 0,
        }),
      );

      await viewModel.search(categoryKey: 'ai', maxResults: 10);

      expect(viewModel.state, ExploreScreenState.empty);
      expect(viewModel.searchResult!.candidates, isEmpty);
    });

    test('selection toggles and select all', () async {
      apiClient.respondWith(
        '/v1/custom-search',
        ApiResult.success(<String, Object?>{
          'session_id': 'sess-123',
          'category_key': 'ai',
          'category_name': 'AI',
          'candidates': <Map<String, Object?>>[
            <String, Object?>{
              'candidate_id': 'cand-1',
              'arxiv_id': '2501.00001',
              'revision': 'v1',
              'title': 'Paper 1',
              'authors': <String>['A'],
              'abstract_en': 'Text',
              'published_at': '2026-09-01T00:00:00Z',
              'source_url': 'https://arxiv.org/abs/2501.00001',
              'search_rank': 1,
            },
            <String, Object?>{
              'candidate_id': 'cand-2',
              'arxiv_id': '2501.00002',
              'revision': 'v1',
              'title': 'Paper 2',
              'authors': <String>['B'],
              'abstract_en': 'Text',
              'published_at': '2026-09-01T00:00:00Z',
              'source_url': 'https://arxiv.org/abs/2501.00002',
              'search_rank': 2,
            },
          ],
          'total_found': 2,
          'total_excluded': 0,
          'total_no_html': 0,
        }),
      );

      await viewModel.search(categoryKey: 'ai', maxResults: 2);
      expect(viewModel.selectedCount, 0);

      viewModel.toggleCandidate('cand-1');
      expect(viewModel.selectedCount, 1);
      expect(viewModel.selectedIds.contains('cand-1'), isTrue);

      viewModel.selectAll();
      expect(viewModel.selectedCount, 2);

      viewModel.deselectAll();
      expect(viewModel.selectedCount, 0);
    });

    test('generateSelected transitions to generated state', () async {
      apiClient.respondWith(
        '/v1/custom-search',
        ApiResult.success(<String, Object?>{
          'session_id': 'sess-123',
          'category_key': 'ai',
          'category_name': 'AI',
          'candidates': <Map<String, Object?>>[
            <String, Object?>{
              'candidate_id': 'cand-1',
              'arxiv_id': '2501.00001',
              'revision': 'v1',
              'title': 'Paper 1',
              'authors': <String>['A'],
              'abstract_en': 'Text',
              'published_at': '2026-09-01T00:00:00Z',
              'source_url': 'https://arxiv.org/abs/2501.00001',
              'search_rank': 1,
            },
          ],
          'total_found': 1,
          'total_excluded': 0,
          'total_no_html': 0,
        }),
      );
      apiClient.respondWith(
        '/v1/custom-search/sess-123/generate',
        ApiResult.success(<String, Object?>{
          'generated_count': 1,
          'skipped_count': 0,
          'generated_papers': <Map<String, Object?>>[
            <String, Object?>{
              'paper_id': 'paper-uuid-1',
              'job_id': 'job-uuid-1',
              'title': 'Paper 1',
            },
          ],
        }),
      );

      await viewModel.search(categoryKey: 'ai', maxResults: 1);
      viewModel.toggleCandidate('cand-1');
      await viewModel.generateSelected();

      expect(viewModel.state, ExploreScreenState.generated);
      expect(viewModel.generateResult!.generatedCount, 1);
      expect(viewModel.generateResult!.generatedPapers.length, 1);
      expect(
        viewModel.generateResult!.generatedPapers.first.paperId,
        'paper-uuid-1',
      );
      expect(
        viewModel.generateResult!.generatedPapers.first.jobId,
        'job-uuid-1',
      );
    });

    test(
      'holding area survives navigation through the backend session',
      () async {
        apiClient.respondWith(
          '/v1/custom-search',
          ApiResult.success(<String, Object?>{
            'session_id': 'sess-123',
            'category_key': 'ai',
            'category_name': 'AI',
            'candidates': <Map<String, Object?>>[
              <String, Object?>{
                'candidate_id': 'cand-1',
                'arxiv_id': '2501.00001',
                'revision': 'v1',
                'title': 'Paper 1',
                'authors': <String>['A'],
                'abstract_en': 'Text',
                'published_at': '2026-09-01T00:00:00Z',
                'source_url': 'https://arxiv.org/abs/2501.00001',
                'search_rank': 1,
              },
            ],
            'total_found': 1,
            'total_excluded': 0,
            'total_no_html': 0,
          }),
        );

        await viewModel.search(categoryKey: 'ai', maxResults: 1);
        viewModel.toggleCandidate('cand-1');

        final rebuilt = ExploreViewModel(repository: repository);

        expect(rebuilt.state, ExploreScreenState.results);
        expect(rebuilt.searchResult!.sessionId, 'sess-123');
        expect(rebuilt.selectedIds, contains('cand-1'));
        expect(rebuilt.hasHoldingArea, isTrue);
        rebuilt.dispose();
      },
    );

    test('failed re-search keeps the previous holding area', () async {
      apiClient.respondWith(
        '/v1/custom-search',
        ApiResult.success(<String, Object?>{
          'session_id': 'sess-123',
          'category_key': 'ai',
          'category_name': 'AI',
          'candidates': <Map<String, Object?>>[
            <String, Object?>{
              'candidate_id': 'cand-1',
              'arxiv_id': '2501.00001',
              'revision': 'v1',
              'title': 'Paper 1',
              'authors': <String>['A'],
              'abstract_en': 'Text',
              'published_at': '2026-09-01T00:00:00Z',
              'source_url': 'https://arxiv.org/abs/2501.00001',
              'search_rank': 1,
            },
          ],
          'total_found': 1,
          'total_excluded': 0,
          'total_no_html': 0,
        }),
      );
      await viewModel.search(categoryKey: 'ai', maxResults: 1);
      apiClient.respondWith(
        '/v1/custom-search',
        ApiResult<Object?>.failure(ApiError.fromStatusCode(503)),
      );

      await viewModel.search(categoryKey: 'nlp', maxResults: 3);

      expect(viewModel.state, ExploreScreenState.error);
      expect(viewModel.hasHoldingArea, isTrue);

      viewModel.restoreHoldingArea();

      expect(viewModel.state, ExploreScreenState.results);
      expect(viewModel.searchResult!.sessionId, 'sess-123');
    });

    test('successful generation consumes the holding area', () async {
      apiClient.respondWith(
        '/v1/custom-search',
        ApiResult.success(<String, Object?>{
          'session_id': 'sess-123',
          'category_key': 'ai',
          'category_name': 'AI',
          'candidates': <Map<String, Object?>>[
            <String, Object?>{
              'candidate_id': 'cand-1',
              'arxiv_id': '2501.00001',
              'revision': 'v1',
              'title': 'Paper 1',
              'authors': <String>['A'],
              'abstract_en': 'Text',
              'published_at': '2026-09-01T00:00:00Z',
              'source_url': 'https://arxiv.org/abs/2501.00001',
              'search_rank': 1,
            },
          ],
          'total_found': 1,
          'total_excluded': 0,
          'total_no_html': 0,
        }),
      );
      apiClient.respondWith(
        '/v1/custom-search/sess-123/generate',
        ApiResult.success(<String, Object?>{
          'generated_count': 1,
          'skipped_count': 0,
          'generated_papers': <Map<String, Object?>>[
            {'paper_id': 'paper-1', 'job_id': 'job-1', 'title': 'Paper'},
          ],
        }),
      );

      await viewModel.search(categoryKey: 'ai', maxResults: 1);
      viewModel.toggleCandidate('cand-1');
      await viewModel.generateSelected();

      expect(viewModel.hasHoldingArea, isFalse);
    });

    test('resetToForm retains last category and maxResults', () async {
      apiClient.respondWith(
        '/v1/custom-search',
        ApiResult.success(<String, Object?>{
          'session_id': 'sess-123',
          'category_key': 'nlp',
          'category_name': 'Natural Language Processing',
          'candidates': <Map<String, Object?>>[],
          'total_found': 0,
          'total_excluded': 0,
          'total_no_html': 0,
        }),
      );

      await viewModel.search(categoryKey: 'nlp', maxResults: 7);
      viewModel.resetToForm();

      expect(viewModel.state, ExploreScreenState.initial);
      expect(viewModel.lastCategoryKey, 'nlp');
      expect(viewModel.lastMaxResults, 7);
    });
  });

  group('ExploreScreen widget tests', () {
    late FakeCoreApiClient apiClient;
    late CoreExploreRepository repository;
    late ExploreViewModel viewModel;

    setUp(() {
      apiClient = FakeCoreApiClient();
      repository = CoreExploreRepository(
        client: apiClient,
        metadataFactory: ({idempotencyKey}) => ApiRequestMetadata(
          correlationId: 'corr-1',
          idempotencyKey: idempotencyKey,
        ),
      );
      viewModel = ExploreViewModel(repository: repository);
    });

    testWidgets('renders initial form state correctly', (tester) async {
      await tester.pumpWidget(
        MaterialApp(home: ExploreScreen(viewModel: viewModel)),
      );
      await tester.pumpAndSettle();

      expect(find.text('Explore'), findsOneWidget);
      expect(find.textContaining('Search recent arXiv papers'), findsOneWidget);
      expect(find.text('Browse by category'), findsOneWidget);
    });

    testWidgets('renders results state after search', (tester) async {
      apiClient.respondWith(
        '/v1/custom-search',
        ApiResult.success(<String, Object?>{
          'session_id': 'sess-1',
          'category_key': 'ai',
          'category_name': 'Artificial Intelligence',
          'candidates': <Map<String, Object?>>[
            <String, Object?>{
              'candidate_id': 'cand-1',
              'arxiv_id': '2501.00001',
              'revision': 'v1',
              'title': 'Test Paper AI',
              'authors': <String>['Alice'],
              'abstract_en': 'Abstract text for testing',
              'published_at': '2026-09-01T00:00:00Z',
              'source_url': 'https://arxiv.org/abs/2501.00001',
              'search_rank': 1,
            },
          ],
          'total_found': 1,
          'total_excluded': 0,
          'total_no_html': 0,
        }),
      );

      await tester.pumpWidget(
        MaterialApp(home: ExploreScreen(viewModel: viewModel)),
      );
      await tester.pumpAndSettle();

      await viewModel.search(categoryKey: 'ai', maxResults: 5);
      await tester.pumpAndSettle();

      expect(find.text('Test Paper AI'), findsOneWidget);
      expect(find.text('Search again'), findsOneWidget);
      expect(find.textContaining('Create Report'), findsOneWidget);
    });

    testWidgets('renders generated paper titles after generation', (
      tester,
    ) async {
      apiClient.respondWith(
        '/v1/custom-search',
        ApiResult.success(<String, Object?>{
          'session_id': 'sess-1',
          'category_key': 'ai',
          'category_name': 'Artificial Intelligence',
          'candidates': <Map<String, Object?>>[
            <String, Object?>{
              'candidate_id': 'cand-1',
              'arxiv_id': '2501.00001',
              'revision': 'v1',
              'title': 'Test Paper AI',
              'authors': <String>['Alice'],
              'abstract_en': 'Abstract text',
              'published_at': '2026-09-01T00:00:00Z',
              'source_url': 'https://arxiv.org/abs/2501.00001',
              'search_rank': 1,
            },
          ],
          'total_found': 1,
          'total_excluded': 0,
          'total_no_html': 0,
        }),
      );
      apiClient.respondWith(
        '/v1/custom-search/sess-1/generate',
        ApiResult.success(<String, Object?>{
          'generated_count': 1,
          'skipped_count': 0,
          'generated_papers': <Map<String, Object?>>[
            <String, Object?>{
              'paper_id': 'paper-uuid-1',
              'job_id': 'job-uuid-1',
              'title': 'Judul laporan terpilih',
            },
          ],
        }),
      );

      await tester.pumpWidget(
        MaterialApp(home: ExploreScreen(viewModel: viewModel)),
      );
      await tester.pumpAndSettle();

      await viewModel.search(categoryKey: 'ai', maxResults: 1);
      await tester.pumpAndSettle();
      viewModel.toggleCandidate('cand-1');
      await viewModel.generateSelected();
      await tester.pumpAndSettle();

      expect(
        find.byKey(const ValueKey('explore-generated-paper-paper-uuid-1')),
        findsOneWidget,
      );
      expect(find.text('Judul laporan terpilih'), findsOneWidget);
    });

    testWidgets('renders empty state when no papers found', (tester) async {
      apiClient.respondWith(
        '/v1/custom-search',
        ApiResult.success(<String, Object?>{
          'session_id': 'sess-2',
          'category_key': 'ai',
          'category_name': 'Artificial Intelligence',
          'candidates': <Map<String, Object?>>[],
          'total_found': 0,
          'total_excluded': 0,
          'total_no_html': 0,
        }),
      );

      await tester.pumpWidget(
        MaterialApp(home: ExploreScreen(viewModel: viewModel)),
      );
      await tester.pumpAndSettle();

      await viewModel.search(categoryKey: 'ai', maxResults: 5);
      await tester.pumpAndSettle();

      expect(find.textContaining('No new papers found'), findsOneWidget);
      expect(find.text('Search again'), findsOneWidget);
    });
  });
}
