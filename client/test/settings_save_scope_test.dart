// Memverifikasi editor kategori tidak mengirim pengaturan lain saat dibuka atau dibatalkan.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/features/reader/reader_preferences.dart';
import 'package:cortex_research_client/features/settings/core_settings_workflow_repository.dart';
import 'package:cortex_research_client/features/settings/settings_workflow_screen.dart';
import 'support/settings_reader_support.dart';

/// Menjaga operasi kategori tetap terpisah dari jadwal dan format laporan.
void main() {
  testWidgets(
    'category editor opens from a single Settings action without saving',
    (tester) async {
      final client = RecordingCoreApiClient(
        fetchResults: settingsReaderLoadResults(),
      );
      final preferences = ReaderPreferencesStore(
        repository: SettingsReaderPreferencesDouble(),
      );
      addTearDown(preferences.dispose);
      await tester.pumpWidget(
        MaterialApp(
          home: CoreSettingsWorkflowScreen(
            repository: CoreSettingsWorkflowRepository(
              client: client,
              metadataFactory: settingsReaderMetadata,
            ),
            readerPreferences: preferences,
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.byType(ExpansionTile), findsNothing);
      await tester.tap(
        find.byKey(const ValueKey('settings-choose-subcategories')),
      );
      await tester.pumpAndSettle();
      expect(find.text('Categories'), findsOneWidget);
      expect(find.text('Selected'), findsOneWidget);
      expect(client.commands, isEmpty);
      await tester.binding.handlePopRoute();
      await tester.pumpAndSettle();
      expect(
        find.byKey(const ValueKey('settings-choose-subcategories')),
        findsOneWidget,
      );
      expect(client.commands, isEmpty);
    },
  );
}
