// Memverifikasi pemilih format dan payload penyimpanan yang tidak menimpa pengaturan lain.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/features/settings/core_settings_workflow_repository.dart';
import 'package:cortex_research_client/features/settings/default_format_dialog.dart';
import 'package:cortex_research_client/features/settings/settings_workflow_models.dart';
import 'support/settings_reader_support.dart';

/// Menjaga pilihan lokal, kegagalan server dan batas payload PATCH format.
void main() {
  test(
    'format patch preserves generation fields without schedule or category mutation',
    () async {
      final client = RecordingCoreApiClient(
        fetchResults: settingsReaderLoadResults(),
      );
      final repository = CoreSettingsWorkflowRepository(
        client: client,
        metadataFactory: settingsReaderMetadata,
      );
      final data = await repository.load();
      await repository.saveDefaultFormat(
        settings: data.settings,
        pipelineVersion: 'prose_summary_v1',
      );
      final command = client.commands.single;
      expect(command.path, '/v1/settings');
      expect(command.method, 'PATCH');
      expect(command.body, {
        'base_version': data.settings.version,
        'generation_config': {
          ...data.settings.generationConfig,
          'default_pipeline_version': 'prose_summary_v1',
        },
      });
    },
  );
  for (final failed in [false, true]) {
    testWidgets('format dialog saves explicitly with failed=$failed', (
      tester,
    ) async {
      final saved = <String>[];
      await tester.pumpWidget(
        MaterialApp(
          home: Builder(
            builder: (context) => TextButton(
              onPressed: () => showDefaultFormatDialog(
                context,
                current: 'html_single_paper_v2',
                onSave: (value) async {
                  saved.add(value);
                  if (failed) {
                    throw const SettingsWorkflowFailure('Save failed');
                  }
                },
              ),
              child: const Text('Open'),
            ),
          ),
        ),
      );
      await tester.tap(find.text('Open'));
      await tester.pumpAndSettle();
      await tester.tap(
        find.byKey(const ValueKey('default-format-prose_summary_v1')),
      );
      await tester.pump();
      expect(saved, isEmpty);
      await tester.tap(find.byKey(const ValueKey('default-format-save')));
      await tester.pumpAndSettle();
      expect(saved, ['prose_summary_v1']);
      if (failed) {
        expect(find.text('Save failed'), findsOneWidget);
        expect(
          tester
              .widget<ListTile>(
                find.byKey(const ValueKey('default-format-prose_summary_v1')),
              )
              .selected,
          isTrue,
        );
      } else {
        expect(find.byKey(const ValueKey('default-format-save')), findsNothing);
      }
    });
  }
}
