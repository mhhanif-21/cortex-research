// Purpose: memverifikasi katalog kategori Explore, state jujur, dan alur pencarian.

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/api/core_api_client.dart';
import 'package:cortex_research_client/core/theme/app_theme.dart';
import 'package:cortex_research_client/features/explore/core_explore_repository.dart';
import 'package:cortex_research_client/features/explore/explore_catalog_screens.dart';
import 'package:cortex_research_client/features/explore/explore_models.dart';
import 'package:cortex_research_client/features/explore/explore_screen.dart';
import 'package:cortex_research_client/features/explore/explore_view_model.dart';

import 'support/fake_core_api_client.dart';
import 'support/theme_conformance.dart';

const _catalogPath = '/v1/settings/categories/catalog';
const _searchPath = '/v1/custom-search';

Map<String, Object?> _catalogPayload() => <String, Object?>{
  'source': 'arxiv_live',
  'groups': <Object?>[
    <String, Object?>{
      'key': 'biology',
      'name': 'Biology',
      'subcategories': <Object?>[
        <String, Object?>{
          'key': 'bio-neuro',
          'name': 'Neuroscience',
          'arxiv_category': 'q-bio.NC',
        },
        <String, Object?>{
          'key': 'bio-genomics',
          'name': 'Genomics',
          'arxiv_category': 'q-bio.GN',
        },
      ],
    },
    <String, Object?>{
      'key': 'cs',
      'name': 'Computer Science',
      'subcategories': <Object?>[
        <String, Object?>{
          'key': 'cs-ai',
          'name': 'Artificial Intelligence',
          'arxiv_category': 'cs.AI',
        },
      ],
    },
  ],
};

Map<String, Object?> _searchPayload({required bool empty}) => <String, Object?>{
  'session_id': 'sess-catalog',
  'category_key': 'bio-neuro',
  'category_name': 'Neuroscience',
  'candidates': empty
      ? <Object?>[]
      : <Object?>[
          <String, Object?>{
            'candidate_id': 'cand-1',
            'arxiv_id': '2501.00001',
            'revision': 'v1',
            'title': 'Test Paper',
            'authors': <String>['Alice'],
            'abstract_en': 'Abstract text',
            'published_at': '2026-09-01T00:00:00Z',
            'source_url': 'https://arxiv.org/abs/2501.00001',
            'search_rank': 1,
          },
        ],
  'total_found': empty ? 0 : 1,
  'total_excluded': 0,
  'total_no_html': 0,
};

CoreExploreRepository _repository(CoreApiClient client) =>
    CoreExploreRepository(
      client: client,
      metadataFactory: ({idempotencyKey}) => ApiRequestMetadata(
        correlationId: 'corr-catalog',
        idempotencyKey: idempotencyKey,
      ),
    );

/// Klien uji yang menahan pemuatan katalog sampai diselesaikan pengujian.
class _PendingCatalogClient implements CoreApiClient {
  final Completer<ApiResult<Object?>> _pending =
      Completer<ApiResult<Object?>>();

  /// Menyelesaikan pemuatan katalog yang tertunda dengan katalog sukses.
  void complete() =>
      _pending.complete(ApiResult<Object?>.success(_catalogPayload()));

  @override
  Future<ApiResult<T>> fetch<T>(ApiQuery<T> query) async {
    final result = await _pending.future;
    return result as ApiResult<T>;
  }

  @override
  Future<ApiResult<T>> send<T>(ApiCommand<T> command) async =>
      ApiResult<T>.success(null);
}

void main() {
  testWidgets(
    'catalog overview renders groups and subcategories on all themes',
    (tester) async {
      final api = FakeCoreApiClient();
      api.respondWith(_catalogPath, ApiResult.success(_catalogPayload()));
      final viewModel = ExploreViewModel(repository: _repository(api));
      await viewModel.loadCatalog();

      await pumpForAllThemes(
        tester,
        (context) => ExploreCategoriesOverviewScreen(viewModel: viewModel),
      );
      expect(
        find.byKey(const ValueKey('explore-catalog-group-biology')),
        findsOneWidget,
      );
      expect(find.textContaining('Neuroscience'), findsWidgets);

      final group = viewModel.catalog!.groupByKey('biology')!;
      await pumpForAllThemes(
        tester,
        (context) =>
            ExploreSubcategoriesScreen(viewModel: viewModel, group: group),
      );
      expect(find.text('Neuroscience'), findsOneWidget);
      expect(find.text('Genomics'), findsOneWidget);

      viewModel.dispose();
    },
  );

  testWidgets('catalog renders without overflow at large text scale', (
    tester,
  ) async {
    final api = FakeCoreApiClient();
    api.respondWith(_catalogPath, ApiResult.success(_catalogPayload()));
    final viewModel = ExploreViewModel(repository: _repository(api));
    await viewModel.loadCatalog();
    final group = viewModel.catalog!.groupByKey('biology')!;

    await pumpForAllThemes(
      tester,
      (context) => ExploreCategoriesOverviewScreen(viewModel: viewModel),
      textScale: 1.3,
    );
    await pumpForAllThemes(
      tester,
      (context) =>
          ExploreSubcategoriesScreen(viewModel: viewModel, group: group),
      textScale: 1.3,
    );
    viewModel.dispose();
  });

  testWidgets('catalog shows the loading state while the fetch is pending', (
    tester,
  ) async {
    final client = _PendingCatalogClient();
    final viewModel = ExploreViewModel(repository: _repository(client));

    // Spinner beranimasi terus sehingga pemompaan tidak boleh menunggu settle.
    for (final colorTheme in AppColorTheme.values) {
      for (final mode in AppThemeMode.values) {
        await tester.binding.setSurfaceSize(const Size(390, 844));
        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.forPreferences(
              AppAppearancePreferences(colorTheme: colorTheme, themeMode: mode),
            ),
            home: ExploreCategoriesOverviewScreen(viewModel: viewModel),
          ),
        );
        await tester.pump();
        expect(
          find.byKey(const ValueKey('explore-catalog-loading')),
          findsOneWidget,
        );
      }
    }
    addTearDown(() => tester.binding.setSurfaceSize(null));

    client.complete();
    await tester.pumpAndSettle();
    expect(
      find.byKey(const ValueKey('explore-catalog-group-biology')),
      findsOneWidget,
    );
    viewModel.dispose();
  });

  testWidgets('catalog shows the empty state without groups', (tester) async {
    final api = FakeCoreApiClient();
    api.respondWith(
      _catalogPath,
      ApiResult.success(<String, Object?>{
        'source': 'arxiv_live',
        'groups': <Object?>[],
      }),
    );
    final viewModel = ExploreViewModel(repository: _repository(api));
    await viewModel.loadCatalog();
    expect(viewModel.catalogState, ExploreCatalogLoadState.empty);

    await pumpForAllThemes(
      tester,
      (context) => ExploreCategoriesOverviewScreen(viewModel: viewModel),
    );
    expect(find.byKey(const ValueKey('explore-catalog-empty')), findsOneWidget);
    viewModel.dispose();
  });

  testWidgets('catalog error state retries against the real endpoint', (
    tester,
  ) async {
    final api = FakeCoreApiClient();
    api.respondWith(
      _catalogPath,
      ApiResult<Object?>.failure(ApiError.fromStatusCode(503)),
    );
    final viewModel = ExploreViewModel(repository: _repository(api));
    await viewModel.loadCatalog();
    expect(viewModel.catalogState, ExploreCatalogLoadState.error);

    await pumpForAllThemes(
      tester,
      (context) => ExploreCategoriesOverviewScreen(viewModel: viewModel),
    );
    expect(find.byKey(const ValueKey('explore-catalog-error')), findsOneWidget);

    api.respondWith(_catalogPath, ApiResult.success(_catalogPayload()));
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(
      find.byKey(const ValueKey('explore-catalog-group-biology')),
      findsOneWidget,
    );
    viewModel.dispose();
  });

  testWidgets('selecting a subcategory starts a search on all themes', (
    tester,
  ) async {
    for (final colorTheme in AppColorTheme.values) {
      for (final mode in AppThemeMode.values) {
        final api = FakeCoreApiClient();
        api.respondWith(_catalogPath, ApiResult.success(_catalogPayload()));
        api.respondWith(
          _searchPath,
          ApiResult.success(_searchPayload(empty: false)),
        );
        final viewModel = ExploreViewModel(repository: _repository(api));

        await pumpForTheme(
          tester,
          (context) => ExploreScreen(
            key: ValueKey('$colorTheme-$mode'),
            viewModel: viewModel,
            openCategoriesDirectly: true,
          ),
          colorTheme: colorTheme,
          mode: mode,
        );
        expect(find.text('Submit via arXiv ID / Link'), findsNothing);
        expect(find.text('Browse by category'), findsNothing);
        await tester.tap(
          find.byKey(const ValueKey('explore-catalog-group-biology')),
        );
        await tester.pumpAndSettle();
        await tester.tap(
          find.byKey(const ValueKey('explore-subcategory-bio-neuro')),
        );
        await tester.pumpAndSettle();

        expect(find.text('Test Paper'), findsOneWidget);
        expect(viewModel.searchResult!.categoryKey, 'bio-neuro');
        final searchRequest = api.requests.firstWhere(
          (request) => request.path == _searchPath && request.method == 'POST',
        );
        expect(
          (searchRequest.body as Map<String, Object?>)['category_key'],
          'bio-neuro',
        );
        await tester.ensureVisible(find.text('Search again'));
        await tester.tap(find.text('Search again'));
        await tester.pumpAndSettle();
        expect(
          Navigator.of(
            tester.element(find.byType(ExploreCategoriesOverviewScreen)),
          ).canPop(),
          isFalse,
        );
        await tester.tap(
          find.byKey(const ValueKey('explore-catalog-group-biology')),
        );
        await tester.pumpAndSettle();
        await tester.tap(
          find.byKey(const ValueKey('explore-subcategory-bio-neuro')),
        );
        await tester.pumpAndSettle();
        expect(find.text('Test Paper'), findsOneWidget);
        await tester.tap(find.byIcon(Icons.arrow_back_ios_new_rounded));
        await tester.pumpAndSettle();
        expect(
          find.byKey(const ValueKey('explore-catalog-overview')),
          findsOneWidget,
        );
        expect(find.text('Back to search results'), findsOneWidget);
        expect(find.text('Submit via arXiv ID / Link'), findsNothing);
        await tester.pumpWidget(const SizedBox.shrink());
        viewModel.dispose();
      }
    }
  });

  testWidgets('search empty state is distinct from the error state', (
    tester,
  ) async {
    final api = FakeCoreApiClient();
    api.respondWith(
      _searchPath,
      ApiResult.success(_searchPayload(empty: true)),
    );
    final viewModel = ExploreViewModel(repository: _repository(api));
    await viewModel.search(
      categoryKey: 'bio-neuro',
      maxResults: 10,
      categoryLabel: 'Neuroscience',
    );

    await pumpForAllThemes(
      tester,
      (context) => ExploreScreen(viewModel: viewModel),
    );
    expect(find.byKey(const ValueKey('explore-search-empty')), findsOneWidget);
    expect(find.byKey(const ValueKey('explore-search-error')), findsNothing);
    viewModel.dispose();
  });

  testWidgets('search error state is honest and retries the last search', (
    tester,
  ) async {
    final api = FakeCoreApiClient();
    api.respondWith(
      _searchPath,
      ApiResult<Object?>.failure(ApiError.fromStatusCode(503)),
    );
    final viewModel = ExploreViewModel(repository: _repository(api));
    await viewModel.search(
      categoryKey: 'bio-neuro',
      maxResults: 10,
      categoryLabel: 'Neuroscience',
    );

    await pumpForAllThemes(
      tester,
      (context) => ExploreScreen(viewModel: viewModel),
    );
    expect(find.byKey(const ValueKey('explore-search-error')), findsOneWidget);
    expect(find.byKey(const ValueKey('explore-search-empty')), findsNothing);

    api.respondWith(
      _searchPath,
      ApiResult.success(_searchPayload(empty: false)),
    );
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(find.text('Test Paper'), findsOneWidget);
    viewModel.dispose();
  });
}
