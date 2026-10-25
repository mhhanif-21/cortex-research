// Menguji konfigurasi dan objek repository pada komposisi runtime produksi.

import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/core/runtime/client_runtime_config.dart';
import 'package:cortex_research_client/core/runtime/production_client_runtime.dart';
import 'package:cortex_research_client/core/auth/supabase_auth.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_repository.dart';
import 'package:cortex_research_client/features/reader/core_reader_repository.dart';
import 'package:cortex_research_client/features/reader/core_reader_preferences_repository.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_api.dart';
import 'support/fake_core_api_client.dart';
import 'support/session_cache_test_support.dart';

void main() {
  test('production config rejects a fake repository binding', () {
    const config = ClientRuntimeConfig(
      coreApiBaseUrl: 'https://core.example.com',
      supabaseUrl: 'https://project.supabase.co',
      supabaseAnonKey: 'public-anon-key',
      androidApplicationId: 'com.example.app',
      repositoryBinding: 'fake-core-api-client',
    );

    expect(config.isProductionReady, isFalse);
    expect(config.validationError, contains('mock/fake/in-memory'));
  });

  test(
    'runtime binds concrete Core workflow reader and preference adapters',
    () {
      final auth = SupabaseAuthSessionManager(
        anonKey: 'public-anon-key',
        transport: SessionTestTransport(
          (_) async => throw StateError('Unexpected I/O'),
        ),
        store: MemoryAuthSessionStore(),
      );
      final runtime = ProductionClientRuntime(
        config: const ClientRuntimeConfig(
          coreApiBaseUrl: 'https://core.example.com',
          supabaseUrl: 'https://project.supabase.co',
          supabaseAnonKey: 'public-anon-key',
          androidApplicationId: 'com.example.app',
        ),
        auth: auth,
        client: FakeCoreApiClient(),
      );
      addTearDown(auth.dispose);
      addTearDown(runtime.dispose);
      expect(runtime.workflowRepository, isA<CoreWorkflowRepository>());
      expect(runtime.reportPipelineApi, isA<CoreReportPipelineApi>());
      expect(runtime.readerRepository, isA<CoreReaderRepository>());
      expect(
        runtime.readerPreferencesRepository,
        isA<CoreReaderPreferencesRepository>(),
      );
    },
  );
}
