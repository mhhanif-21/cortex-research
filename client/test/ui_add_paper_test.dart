// Memverifikasi layar Add Paper arXiv pada enam kombinasi tema dan beragam state jujur.
// Seluruh state diturunkan dari respons pratinjau dan submit nyata, bukan data tebakan.

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/core/theme/app_theme.dart';
import 'package:cortex_research_client/core/ui/app_controls.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_repository.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_screens.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_models.dart';
import 'package:cortex_research_client/features/settings/core_settings_workflow_repository.dart';

import 'support/fake_core_api_client.dart';
import 'support/settings_reader_support.dart';
import 'support/theme_conformance.dart';

void main() {
  test(
    'manual reference syntax rejects foreign substrings and invalid versions',
    () {
      for (final value in [
        '2401.12345',
        '0704.0001v2',
        'https://arxiv.org/abs/2401.12345v2/',
        'https://arxiv.org/pdf/2401.12345v2.pdf?download=true#abstract',
      ]) {
        expect(isArxivInput(value), isTrue, reason: value);
      }
      for (final value in [
        'https://foreign.example/2401.12345',
        'paper 2401.12345',
        'https://arxiv.org.evil/abs/2401.12345',
        '2401.12345suffix',
        '2401.12345v0',
        '2401.12345v02',
        '2413.12345',
        'arxiv.org/abs/2401.12345',
        'https://arxiv.org/abs/2401.12345.pdf',
        'https://arxiv.org/abs/2401.12345?bad=true',
        'https://arxiv.org/abs/2401.12345#unexpected',
        'hep-th/9901001',
      ]) {
        expect(isArxivInput(value), isFalse, reason: value);
      }
    },
  );

  ApiRequestMetadata metadata({String? idempotencyKey}) => ApiRequestMetadata(
    correlationId: '11111111-1111-1111-1111-111111111111',
    idempotencyKey: idempotencyKey,
  );

  Map<String, Object?> previewPayload({
    String identifier = '2610.04821',
    String existingStatus = 'none',
    bool withdrawn = false,
    bool hasHtmlSource = true,
    String? reportId,
    String? paperId,
    String? jobId,
  }) => <String, Object?>{
    'identifier': identifier,
    'revision': 'v1',
    'title': 'Routing Sparse Attention for Long-Context Retrieval',
    'authors': <String>['Maya Putri', 'Jonas Okafor'],
    'abstract_en': 'English abstract.',
    'abstract_id': 'Abstrak Indonesia.',
    'translation_status': 'azure_translate',
    'version_options': <Map<String, Object?>>[
      <String, Object?>{'revision': 'v1', 'is_resolved': true},
    ],
    'published_at': '2026-10-01T00:00:00Z',
    'withdrawn': withdrawn,
    'has_html_source': hasHtmlSource,
    'existing_status': existingStatus,
    if (reportId != null) 'report_id': reportId,
    if (paperId != null) 'paper_id': paperId,
    if (jobId != null) 'job_id': jobId,
  };

  Map<String, Object?> queuedOutcome() => <String, Object?>{
    'outcome': 'queued',
    'paper_id': '11111111-1111-1111-1111-111111111111',
    'job_id': '22222222-2222-2222-2222-222222222222',
    'resolved_revision': 'v1',
    'status': 'queued',
  };

  Widget host(
    CoreWorkflowRepository repository, {
    CoreSettingsWorkflowRepository? settingsRepository,
  }) => MaterialApp(
    onGenerateRoute: (settings) {
      final name = settings.name ?? '';
      final label = name == AppRoutes.pending
          ? 'Activity screen'
          : name.startsWith('/reports/')
          ? 'Report screen'
          : 'Unknown route';
      return MaterialPageRoute<void>(
        builder: (_) => Scaffold(body: Text(label)),
      );
    },
    home: ManualArxivScreen(
      repository: repository,
      settingsRepository: settingsRepository,
    ),
  );

  Future<FakeCoreApiClient> pumpScreen(
    WidgetTester tester, {
    required ApiResult<Object?> preview,
    ApiResult<Object?>? submit,
  }) async {
    final client = FakeCoreApiClient()
      ..respondWith<Object?>('/v1/papers/preview', preview)
      ..respondWith<Object?>(
        '/v1/papers/manual',
        submit ?? ApiResult<Object?>.success(queuedOutcome()),
      );
    // Widget netral memaksa pohon MaterialApp baru agar state antar skenario bersih.
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pumpWidget(
      host(CoreWorkflowRepository(client: client, metadataFactory: metadata)),
    );
    await tester.pumpAndSettle();
    return client;
  }

  Future<void> check(WidgetTester tester, String input) async {
    await tester.enterText(
      find.byKey(const ValueKey('manual-arxiv-input')),
      input,
    );
    await tester.tap(find.byKey(const ValueKey('manual-arxiv-submit')));
    await tester.pumpAndSettle();
  }

  Future<void> generate(WidgetTester tester) async {
    await tester.tap(find.byKey(const ValueKey('manual-arxiv-generate')));
    await tester.pumpAndSettle();
  }

  int manualRequests(FakeCoreApiClient client) => client.requests
      .where((request) => request.path == '/v1/papers/manual')
      .length;

  testWidgets('add paper shell renders on all six theme combinations', (
    tester,
  ) async {
    await pumpForAllThemes(tester, (context) {
      final client = FakeCoreApiClient()
        ..respondWith<Object?>(
          '/v1/papers/preview',
          ApiResult<Object?>.success(previewPayload()),
        );
      return ManualArxivScreen(
        repository: CoreWorkflowRepository(
          client: client,
          metadataFactory: metadata,
        ),
      );
    });
  });

  testWidgets('empty and invalid input never call the backend', (tester) async {
    final client = await pumpScreen(
      tester,
      preview: ApiResult<Object?>.success(previewPayload()),
    );

    await check(tester, '10.1101/2026.10.12.612345');
    expect(
      find.byKey(const ValueKey('manual-arxiv-accepted-formats')),
      findsOneWidget,
    );
    expect(find.text('arXiv ID'), findsOneWidget);
    expect(find.text('arXiv link'), findsOneWidget);
    expect(find.text('DOI'), findsNothing);

    await check(tester, '');
    expect(
      find.byKey(const ValueKey('manual-arxiv-accepted-formats')),
      findsOneWidget,
    );
    expect(client.requests, isEmpty);
  });

  testWidgets('not found state uses the real response message', (tester) async {
    await pumpScreen(
      tester,
      preview: ApiResult<Object?>.failure(
        const ApiError(
          kind: ApiErrorKind.notFound,
          statusCode: 404,
          message: 'arXiv has no paper with this ID.',
        ),
      ),
    );

    await check(tester, '2610.99999');

    expect(
      find.byKey(const ValueKey('manual-arxiv-not-found')),
      findsOneWidget,
    );
    expect(find.textContaining('arXiv has no paper'), findsOneWidget);
  });

  testWidgets('duplicate ready offers opening the existing report', (
    tester,
  ) async {
    final client = await pumpScreen(
      tester,
      preview: ApiResult<Object?>.success(
        previewPayload(
          existingStatus: 'ready',
          reportId: '33333333-3333-3333-3333-333333333333',
          paperId: '44444444-4444-4444-4444-444444444444',
        ),
      ),
    );

    await check(tester, '2610.04821');

    final action = find.byKey(const ValueKey('manual-arxiv-duplicate-open'));
    expect(action, findsOneWidget);
    expect(find.text('Open existing report'), findsOneWidget);
    expect(manualRequests(client), 0);

    await tester.ensureVisible(action);
    await tester.pumpAndSettle();
    await tester.tap(action);
    await tester.pumpAndSettle();
    expect(find.text('Report screen'), findsOneWidget);
  });

  for (final status in <String>['processing', 'deferred']) {
    testWidgets('duplicate $status routes to Activity', (tester) async {
      await pumpScreen(
        tester,
        preview: ApiResult<Object?>.success(
          previewPayload(existingStatus: status),
        ),
      );
      await check(tester, '2610.04821');
      final action = find.byKey(
        const ValueKey('manual-arxiv-duplicate-activity'),
      );
      expect(action, findsOneWidget);
      await tester.ensureVisible(action);
      await tester.pumpAndSettle();
      await tester.tap(action);
      await tester.pumpAndSettle();
      expect(find.text('Activity screen'), findsOneWidget);
    });
  }

  testWidgets('no HTML source never offers an abstract report', (tester) async {
    await pumpScreen(
      tester,
      preview: ApiResult<Object?>.success(previewPayload(hasHtmlSource: false)),
    );

    await check(tester, '2610.03377');

    expect(
      find.byKey(const ValueKey('manual-arxiv-no-source')),
      findsOneWidget,
    );
    expect(find.textContaining('full report is not possible'), findsOneWidget);
    expect(find.byKey(const ValueKey('manual-arxiv-generate')), findsNothing);
    expect(find.textContaining('Generate from abstract'), findsNothing);
  });

  testWidgets('daily limit state shows no quota numbers', (tester) async {
    await pumpScreen(
      tester,
      preview: ApiResult<Object?>.success(previewPayload()),
      submit: ApiResult<Object?>.success(<String, Object?>{
        'outcome': 'deferred',
        'paper_id': '11111111-1111-1111-1111-111111111111',
        'resolved_revision': 'v1',
        'status': 'deferred',
      }),
    );

    await check(tester, '2610.04821');
    await generate(tester);

    expect(
      find.byKey(const ValueKey('manual-arxiv-daily-limit')),
      findsOneWidget,
    );
    expect(find.textContaining('of 10'), findsNothing);
    expect(find.textContaining('10 of'), findsNothing);
  });

  testWidgets('format selection is sent as pipeline_version on submit', (
    tester,
  ) async {
    final client = await pumpScreen(
      tester,
      preview: ApiResult<Object?>.success(previewPayload()),
    );

    await check(tester, '2610.04821');
    final formatChip = find.byKey(
      const ValueKey('manual-arxiv-format-prose_summary_v1'),
    );
    await tester.ensureVisible(formatChip);
    await tester.pumpAndSettle();
    await tester.tap(formatChip);
    await tester.pumpAndSettle();
    await generate(tester);

    expect(client.requests.last.path, '/v1/papers/manual');
    expect(
      client.requests.last.body,
      containsPair('pipeline_version', proseSummaryV1),
    );
    expect(find.text('1 report queued'), findsOneWidget);
  });

  testWidgets('default format from settings seeds the format picker', (
    tester,
  ) async {
    final settingsClient = RecordingCoreApiClient(
      fetchResults: settingsReaderLoadResults(),
    );
    final settingsRepository = CoreSettingsWorkflowRepository(
      client: settingsClient,
      metadataFactory: settingsReaderMetadata,
    );
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/papers/preview',
        ApiResult<Object?>.success(previewPayload()),
      )
      ..respondWith<Object?>(
        '/v1/papers/manual',
        ApiResult<Object?>.success(queuedOutcome()),
      );
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pumpWidget(
      host(
        CoreWorkflowRepository(client: client, metadataFactory: metadata),
        settingsRepository: settingsRepository,
      ),
    );
    await tester.pumpAndSettle();

    await check(tester, '2610.04821');
    final chip = tester.widget<AppChip>(
      find.byKey(const ValueKey('manual-arxiv-format-prose_summary_v1')),
    );
    expect(chip.selected, isTrue);

    await generate(tester);
    expect(
      client.requests.last.body,
      containsPair('pipeline_version', proseSummaryV1),
    );
  });

  testWidgets('withdrawn paper requires confirmation before submit', (
    tester,
  ) async {
    final client = await pumpScreen(
      tester,
      preview: ApiResult<Object?>.success(previewPayload(withdrawn: true)),
    );

    await check(tester, '2610.04821');
    await generate(tester);

    expect(find.text('Paper has been withdrawn'), findsOneWidget);
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();
    expect(manualRequests(client), 0);

    await generate(tester);
    await tester.tap(find.text('Continue'));
    await tester.pumpAndSettle();

    expect(
      client.requests.last.body,
      containsPair('withdrawn_confirmation', true),
    );
    expect(find.text('1 report queued'), findsOneWidget);
  });

  testWidgets('submit success shows Add Submitted and opens Activity', (
    tester,
  ) async {
    await pumpScreen(
      tester,
      preview: ApiResult<Object?>.success(previewPayload()),
    );

    await check(tester, '2610.04821');
    await generate(tester);

    expect(find.text('1 report queued'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('add-submitted-view-activity')));
    await tester.pumpAndSettle();
    expect(find.text('Activity screen'), findsOneWidget);
  });

  testWidgets('submit is not sent twice while the request is busy', (
    tester,
  ) async {
    final gate = Completer<void>();
    final client = _SlowSubmitClient(gate: gate)
      ..respondWith<Object?>(
        '/v1/papers/preview',
        ApiResult<Object?>.success(previewPayload()),
      )
      ..respondWith<Object?>(
        '/v1/papers/manual',
        ApiResult<Object?>.success(queuedOutcome()),
      );
    final repository = CoreWorkflowRepository(
      client: client,
      metadataFactory: metadata,
    );
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pumpWidget(host(repository));
    await tester.pumpAndSettle();
    await check(tester, '2610.04821');

    await tester.tap(find.byKey(const ValueKey('manual-arxiv-generate')));
    await tester.pump();
    await tester.tap(
      find.byKey(const ValueKey('manual-arxiv-generate')),
      warnIfMissed: false,
    );
    await tester.pump();

    gate.complete();
    await tester.pumpAndSettle();

    expect(manualRequests(client), 1);
  });

  testWidgets('found and submitted states avoid overflow at text scale 1.3', (
    tester,
  ) async {
    addTearDown(() => tester.binding.setSurfaceSize(null));
    for (final colorTheme in AppColorTheme.values) {
      for (final mode in AppThemeMode.values) {
        final client = FakeCoreApiClient()
          ..respondWith<Object?>(
            '/v1/papers/preview',
            ApiResult<Object?>.success(previewPayload()),
          )
          ..respondWith<Object?>(
            '/v1/papers/manual',
            ApiResult<Object?>.success(queuedOutcome()),
          );
        await pumpForTheme(
          tester,
          (context) => ManualArxivScreen(
            key: ValueKey('overflow-${colorTheme.name}-${mode.name}'),
            repository: CoreWorkflowRepository(
              client: client,
              metadataFactory: metadata,
            ),
          ),
          colorTheme: colorTheme,
          mode: mode,
          textScale: 1.3,
        );
        await check(tester, '2610.04821');
        expect(
          find.byKey(const ValueKey('manual-arxiv-paper-card')),
          findsOneWidget,
        );
        expect(
          tester.takeException(),
          isNull,
          reason: 'Found state overflow on $colorTheme $mode.',
        );

        await generate(tester);
        expect(find.text('1 report queued'), findsOneWidget);
        expect(
          tester.takeException(),
          isNull,
          reason: 'Submitted state overflow on $colorTheme $mode.',
        );
      }
    }
  });
}

/// Klien yang menahan respons submit manual sampai gate dibuka.
class _SlowSubmitClient extends FakeCoreApiClient {
  _SlowSubmitClient({required this.gate});

  final Completer<void> gate;

  @override
  Future<ApiResult<T>> send<T>(ApiCommand<T> command) async {
    if (command.path == '/v1/papers/manual') {
      requests.add(
        RecordedRequest(
          method: command.method,
          path: command.path,
          headers: command.metadata.toHeaders(),
          body: command.body,
        ),
      );
      await gate.future;
      final response = responses[command.path];
      return (response ?? ApiResult<Object?>.success(null)) as ApiResult<T>;
    }
    return super.send(command);
  }
}
