import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/api/core_api_client.dart';
import 'package:cortex_research_client/features/reader/core_reader_preferences_repository.dart';
import 'package:cortex_research_client/features/reader/reader_models.dart';
import 'support/fake_repositories.dart';
import 'package:cortex_research_client/features/reader/reader_preferences.dart';
import 'package:cortex_research_client/features/reader/reader_screen.dart';
import 'package:cortex_research_client/features/reader/reader_view_model.dart';
import 'package:cortex_research_client/features/reader/v2_report_presentation.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_models.dart';

const _reportId = '33333333-3333-3333-3333-333333333333';
const _assetId = '44444444-4444-4444-4444-444444444444';

void main() {
  test(
    'Core reader preferences use settings version and retain only safe values',
    () async {
      final savedSettings = _settingsPayload()
        ..['personalization_config'] = <String, Object?>{
          'training_help': true,
          'reader_theme': 'dark',
          'reader_font_scale': 1.5,
          'reader_font_family': 'System',
        };
      final client = _RecordingClient(
        fetchResults: _loadResults(),
        commandResults: <String, ApiResult<Object?>>{
          '/v1/settings': ApiResult<Object?>.success(savedSettings),
        },
      );
      final repository = CoreReaderPreferencesRepository(
        client: client,
        metadataFactory: ({String? idempotencyKey}) => ApiRequestMetadata(
          correlationId: '55555555-5555-5555-5555-555555555555',
          idempotencyKey: idempotencyKey,
        ),
      );

      final loaded = await repository.load();
      final saved = await repository.save(
        const ReaderPreferences(theme: ReaderTheme.dark, fontScale: 1.5),
      );

      expect(loaded.theme, ReaderTheme.light);
      expect(saved.theme, ReaderTheme.dark);
      final command = client.commands.single;
      expect(command.method, 'PATCH');
      expect(command.path, '/v1/settings');
      expect(command.body, <String, Object?>{
        'personalization_config': <String, Object?>{
          'training_help': true,
          'reader_theme': 'dark',
          'reader_font_scale': 1.5,
          'reader_font_family': 'System',
          'reader_line_height': 'comfortable',
          'reader_content_width': 'standard',
        },
        'base_version': 7,
      });
    },
  );

  testWidgets(
    'reader accepts only its durable Core asset route and keeps missing figures nonfatal',
    (tester) async {
      addTearDown(() => tester.binding.setSurfaceSize(null));
      await tester.binding.setSurfaceSize(const Size(320, 700));
      final valid = V2ReportPresentation.fromArtifact(
        artifact: _artifact(
          '<figure data-visual-id="valid"><img src="/v1/reports/$_reportId/assets/$_assetId"><figcaption>Durable figure</figcaption></figure>',
        ),
        assetBaseUri: Uri.parse('https://core.example/'),
        assetRequestHeaders: const <String, String>{
          'Authorization': 'Bearer session',
        },
      );
      final invalid = V2ReportPresentation.fromArtifact(
        artifact: _artifact(
          '<figure data-visual-id="missing"><img src="/v1/reports/not-this-report/assets/$_assetId"><figcaption>Missing figure</figcaption></figure>',
        ),
        assetBaseUri: Uri.parse('https://core.example/'),
      );

      expect(
        valid.figures.single.assetPath,
        '/v1/reports/$_reportId/assets/$_assetId',
      );
      expect(valid.assetRequestHeaders['Authorization'], 'Bearer session');
      expect(invalid.figures.single.assetPath, isNull);
      expect(invalid.figures.single.available, isFalse);

      final viewModel = ReaderViewModel(
        repository: FakeReaderRepository(reports: <ReaderReport>[invalid]),
        reportId: _reportId,
      );
      await tester.pumpWidget(
        MaterialApp(home: ReaderScreen(viewModel: viewModel)),
      );
      await tester.pumpAndSettle();

      final readerScroll = find.byType(Scrollable).first;
      final missingFigure = find.text(
        'Figure unavailable: Missing figure',
        skipOffstage: false,
      );
      await tester.scrollUntilVisible(
        missingFigure,
        180,
        scrollable: readerScroll,
      );
      expect(missingFigure, findsOneWidget);
      viewModel.dispose();
    },
  );

  test('non-HTML format report presents markdown, label, and no figures', () {
    final artifact = ReportArtifactRead(
      reportId: _reportId,
      paperId: 'paper-format',
      pipelineVersion: proseSummaryV1,
      formatLabel: 'Prose Summary',
      markdownContent: '# Ringkasan Prosa\n\nIsi ringkasan.',
      htmlContent: null,
      renderedHtmlHash: null,
      signal: const <String, Object?>{},
      generatedAt: DateTime.utc(2026, 8, 31),
    );

    final presentation = V2ReportPresentation.fromArtifact(artifact: artifact);

    expect(presentation.pipelineVersion, proseSummaryV1);
    expect(presentation.authors, isEmpty);
    expect(presentation.formatLabel, 'Prose Summary');
    expect(presentation.title, 'Ringkasan Prosa');
    expect(presentation.markdown, contains('Isi ringkasan.'));
    expect(presentation.figures, isEmpty);
    expect(presentation.offlineMathAvailable, isFalse);
  });
}

Map<String, ApiResult<Object?>> _loadResults() => <String, ApiResult<Object?>>{
  '/v1/settings': ApiResult<Object?>.success(_settingsPayload()),
};

Map<String, Object?> _settingsPayload() => <String, Object?>{
  'timezone': 'Asia/Jakarta',
  'fetch_time': '07:00',
  'notification_time': '08:00',
  'reminder_time': '09:00',
  'generation_config': <String, Object?>{
    'min_reports': 1,
    'max_reports': 4,
    'default_pipeline_version': 'prose_summary_v1',
  },
  'personalization_config': <String, Object?>{'training_help': true},
  'version': 7,
};

ReportArtifactRead _artifact(String html) => ReportArtifactRead(
  reportId: _reportId,
  paperId: 'paper-1',
  pipelineVersion: 'html_single_paper_v2',
  markdownContent:
      '# Narrow report\n\n| Column A | Column B |\n| --- | --- |\n| a | b |',
  htmlContent: html,
  renderedHtmlHash: 'sha256:${List<String>.filled(64, 'a').join()}',
  signal: const <String, Object?>{},
  generatedAt: DateTime.utc(2026, 8, 31),
);

class _RecordingClient implements CoreApiClient {
  _RecordingClient({
    this.fetchResults = const <String, ApiResult<Object?>>{},
    this.commandResults = const <String, ApiResult<Object?>>{},
  });

  final Map<String, ApiResult<Object?>> fetchResults;
  final Map<String, ApiResult<Object?>> commandResults;
  final List<ApiCommand<Object?>> commands = <ApiCommand<Object?>>[];

  @override
  Future<ApiResult<T>> fetch<T>(ApiQuery<T> query) async =>
      _result<T>(fetchResults[query.path]);

  @override
  Future<ApiResult<T>> send<T>(ApiCommand<T> command) async {
    commands.add(command as ApiCommand<Object?>);
    return _result<T>(commandResults[command.path]);
  }

  ApiResult<T> _result<T>(ApiResult<Object?>? result) =>
      (result ?? ApiResult<Object?>.success(null)) as ApiResult<T>;
}
