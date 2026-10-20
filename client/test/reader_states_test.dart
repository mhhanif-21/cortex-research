// Memverifikasi state reader: loading, offline, dan banner cakupan nyata.

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/features/reader/reader_models.dart';
import 'package:cortex_research_client/features/reader/reader_screen.dart';
import 'package:cortex_research_client/features/reader/reader_view_model.dart';

import 'support/fake_repositories.dart';

/// Menyimulasikan kegagalan remote untuk menguji state offline nyata.
class _OfflineReaderRepository
    implements ReaderRepository, RemoteReaderRepository {
  _OfflineReaderRepository({this.cached});

  final ReaderReport? cached;
  var retryCount = 0;
  var offline = true;

  @override
  Future<ReaderReport?> loadCached(String reportId) async => cached;

  @override
  Future<ReaderRemoteLoadResult> loadRemote(String reportId) async {
    retryCount += 1;
    if (offline) {
      return const ReaderRemoteLoadResult(
        state: ReaderRemoteLoadState.offline,
        message:
            'You are offline. This report is not saved on this device yet.',
      );
    }
    return ReaderRemoteLoadResult(
      state: ReaderRemoteLoadState.ready,
      report: cached,
      message: 'Report loaded from Core API.',
    );
  }

  @override
  Future<ReaderRatingOutcome> rateReport({
    required String reportId,
    required int rating,
  }) async => ReaderRatingOutcome.saved();

  @override
  Future<ReaderDeleteOutcome> deleteReport(String reportId) async =>
      ReaderDeleteOutcome.success();
}

/// Menahan pemuatan cache agar state loading dapat diuji.
class _PendingReaderRepository implements ReaderRepository {
  final _pending = Completer<ReaderReport?>();

  @override
  Future<ReaderReport?> loadCached(String reportId) => _pending.future;

  @override
  Future<ReaderRatingOutcome> rateReport({
    required String reportId,
    required int rating,
  }) async => ReaderRatingOutcome.saved();

  @override
  Future<ReaderDeleteOutcome> deleteReport(String reportId) async =>
      ReaderDeleteOutcome.success();
}

ReaderReport _report({
  Map<String, Object?> signal = const <String, Object?>{},
}) {
  return ReaderReport(
    id: '33333333-3333-3333-3333-333333333333',
    title: 'State report',
    authors: 'Research team',
    markdown: '# State report\n\nA short body.',
    sourceUri: '',
    pdfUri: '',
    signal: signal,
  );
}

void main() {
  testWidgets('loading shows chrome and article placeholders', (tester) async {
    final viewModel = ReaderViewModel(
      repository: _PendingReaderRepository(),
      reportId: '33333333-3333-3333-3333-333333333333',
    );
    await tester.pumpWidget(
      MaterialApp(home: ReaderScreen(viewModel: viewModel)),
    );
    await tester.pump();

    expect(find.byKey(const ValueKey('reader-loading')), findsOneWidget);
    expect(find.text('OPENING REPORT'), findsOneWidget);
    expect(find.text('Opening report…'), findsOneWidget);
    expect(find.byKey(const ValueKey('reader-loading-line-0')), findsOneWidget);
    viewModel.dispose();
  });

  testWidgets('offline without cache shows the offline screen and retries', (
    tester,
  ) async {
    final repository = _OfflineReaderRepository();
    final viewModel = ReaderViewModel(
      repository: repository,
      reportId: '33333333-3333-3333-3333-333333333333',
    );
    await tester.pumpWidget(
      MaterialApp(home: ReaderScreen(viewModel: viewModel)),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('reader-offline')), findsOneWidget);
    expect(find.text('You are offline'), findsOneWidget);
    expect(find.textContaining('not saved on this device yet'), findsWidgets);

    await tester.tap(find.byKey(const ValueKey('reader-offline-retry')));
    await tester.pumpAndSettle();
    expect(repository.retryCount, 2);
    expect(find.byKey(const ValueKey('reader-offline')), findsOneWidget);
    viewModel.dispose();
  });

  testWidgets('offline banner appears only for cached copies', (tester) async {
    final repository = _OfflineReaderRepository(cached: _report());
    final viewModel = ReaderViewModel(
      repository: repository,
      reportId: '33333333-3333-3333-3333-333333333333',
    );
    await tester.pumpWidget(
      MaterialApp(home: ReaderScreen(viewModel: viewModel)),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('reader-offline-banner')), findsOneWidget);
    expect(find.text('OFFLINE COPY'), findsOneWidget);
    viewModel.dispose();
  });

  testWidgets('abstract-only and full-text banners need real signals', (
    tester,
  ) async {
    final viewModel = ReaderViewModel(
      repository: FakeReaderRepository(
        reports: <ReaderReport>[
          _report(
            signal: const <String, Object?>{
              'abstract_only': true,
              'full_text_unavailable': true,
            },
          ),
        ],
      ),
      reportId: '33333333-3333-3333-3333-333333333333',
    );
    await tester.pumpWidget(
      MaterialApp(home: ReaderScreen(viewModel: viewModel)),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('reader-abstract-only')), findsOneWidget);
    expect(
      find.byKey(const ValueKey('reader-fulltext-unavailable')),
      findsOneWidget,
    );
    expect(find.text('ABSTRACT ONLY'), findsOneWidget);
    viewModel.dispose();
  });

  testWidgets('no scope banners are shown without signals', (tester) async {
    final viewModel = ReaderViewModel(
      repository: FakeReaderRepository(reports: <ReaderReport>[_report()]),
      reportId: '33333333-3333-3333-3333-333333333333',
    );
    await tester.pumpWidget(
      MaterialApp(home: ReaderScreen(viewModel: viewModel)),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('reader-abstract-only')), findsNothing);
    expect(
      find.byKey(const ValueKey('reader-fulltext-unavailable')),
      findsNothing,
    );
    viewModel.dispose();
  });
}
