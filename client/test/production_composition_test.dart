// Purpose: prove Flutter's production root rejects test adapters and does not
// use an in-memory preferences adapter in its production runtime composition.

import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/core/runtime/client_runtime_config.dart';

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

  test('Flutter production composition has no in-memory runtime adapter', () {
    final runtimeSource = File(
      'lib/core/runtime/production_client_runtime.dart',
    ).readAsStringSync();
    final mainSource = File('lib/main.dart').readAsStringSync();

    expect(
      runtimeSource,
      isNot(contains('InMemoryReaderPreferencesRepository')),
    );
    expect(mainSource, isNot(contains('enableLocalFallback')));
    expect(mainSource, contains('productionRuntime: runtime'));
  });

  test('reader route binds honest highlight and export ports', () {
    final surfaceSource = File('lib/app_route_surface.dart').readAsStringSync();

    expect(surfaceSource, contains('UnavailableReaderHighlightPort'));
    expect(surfaceSource, contains('UnavailableExportPort'));
    expect(
      File(
        'lib/core/runtime/production_client_runtime.dart',
      ).readAsStringSync(),
      contains('FileReaderCacheStore'),
    );
  });
}
