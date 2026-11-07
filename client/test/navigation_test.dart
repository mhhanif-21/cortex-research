// Purpose: verify route guard safety and accessible baseline surfaces.

import 'package:flutter_test/flutter_test.dart';
import 'package:flutter/material.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/core/widgets/primary_navigation_shell.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_repository.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_screens.dart';
import 'support/fake_core_api_client.dart';

void main() {
  final guard = RouteGuard();
  const ownedId = '11111111-1111-1111-1111-111111111111';
  const foreignId = '22222222-2222-2222-2222-222222222222';
  const paperId = '33333333-3333-3333-3333-333333333333';

  test('unauthenticated protected route redirects to login', () {
    final decision = guard.resolve(
      AppRoutes.today,
      const SessionState(isActive: false),
    );

    expect(decision.kind, RouteDecisionKind.redirect);
    expect(decision.path, AppRoutes.login);
  });

  test('legacy onboarding path redirects to provisioned login', () {
    final decision = guard.resolve(
      AppRoutes.legacyOnboarding,
      const SessionState(isActive: true),
    );

    expect(decision.kind, RouteDecisionKind.redirect);
    expect(decision.path, AppRoutes.login);
  });

  test('settings subroutes require an active configured session', () {
    const active = SessionState(isActive: true, isSetupComplete: true);
    for (final path in <String>[
      AppRoutes.settingsAccount,
      AppRoutes.settingsSources,
    ]) {
      final allowed = guard.resolve(path, active);
      expect(allowed.kind, RouteDecisionKind.allow);
      expect(allowed.path, path);

      final blocked = guard.resolve(path, const SessionState(isActive: false));
      expect(blocked.kind, RouteDecisionKind.redirect);
      expect(blocked.path, AppRoutes.login);
    }
  });

  test('unknown settings subroute is not allowed by prefix', () {
    final decision = guard.resolve(
      '/settings/unknown',
      const SessionState(isActive: true, isSetupComplete: true),
    );
    expect(decision.kind, RouteDecisionKind.notFound);
  });

  test('help and system routes require an active configured session', () {
    const active = SessionState(isActive: true, isSetupComplete: true);
    for (final path in <String>[
      AppRoutes.help,
      AppRoutes.helpGuide,
      AppRoutes.helpFaq,
      AppRoutes.helpAbout,
      AppRoutes.helpPrivacy,
    ]) {
      final allowed = guard.resolve(path, active);
      expect(allowed.kind, RouteDecisionKind.allow);
      expect(allowed.path, path);

      final blocked = guard.resolve(path, const SessionState(isActive: false));
      expect(blocked.kind, RouteDecisionKind.redirect);
      expect(blocked.path, AppRoutes.login);
    }
  });

  test('unknown help subroute is not allowed by prefix', () {
    final decision = guard.resolve(
      '/help/unknown',
      const SessionState(isActive: true, isSetupComplete: true),
    );
    expect(decision.kind, RouteDecisionKind.notFound);
  });

  test('unavailable release routes resolve to generic not-found', () {
    const active = SessionState(isActive: true, isSetupComplete: true);
    for (final path in <String>[
      '/settings/usage',
      '/settings/language',
      '/help/feedback',
      '/help/report-problem',
      '/help/data',
      '/system/maintenance',
      '/system/update-required',
      '/export/$ownedId',
    ]) {
      final decision = guard.resolve(path, active);
      expect(decision.kind, RouteDecisionKind.notFound, reason: path);
      expect(decision.path, '/not-found', reason: path);
    }
  });

  test('welcome wizard route requires an active session', () {
    final allowed = guard.resolve(
      AppRoutes.welcome,
      const SessionState(isActive: true, isSetupComplete: true),
    );
    expect(allowed.kind, RouteDecisionKind.allow);
    expect(allowed.path, AppRoutes.welcome);

    final blocked = guard.resolve(
      AppRoutes.welcome,
      const SessionState(isActive: false),
    );
    expect(blocked.kind, RouteDecisionKind.redirect);
    expect(blocked.path, AppRoutes.login);
  });

  test('cross-scope report route becomes generic not-found', () {
    final decision = guard.resolve(
      AppRoutes.report(foreignId),
      const SessionState(isActive: true, scopedResourceIds: {ownedId}),
    );

    expect(decision.kind, RouteDecisionKind.notFound);
    expect(decision.path, '/not-found');
  });

  test('audit skipped detail route enforces session and resource scope', () {
    const active = SessionState(
      isActive: true,
      isSetupComplete: true,
      scopedResourceIds: {ownedId},
    );
    final allowed = guard.resolve(
      AppRoutes.auditSkippedDetail(ownedId),
      active,
    );
    expect(allowed.kind, RouteDecisionKind.allow);
    expect(allowed.path, AppRoutes.auditSkippedDetail(ownedId));

    final foreign = guard.resolve(
      AppRoutes.auditSkippedDetail(foreignId),
      active,
    );
    expect(foreign.kind, RouteDecisionKind.notFound);

    final anonymous = guard.resolve(
      AppRoutes.auditSkippedDetail(ownedId),
      const SessionState(isActive: false),
    );
    expect(anonymous.kind, RouteDecisionKind.redirect);
    expect(anonymous.path, AppRoutes.login);
  });

  test('audit skipped detail rejects non uuid ids', () {
    final decision = guard.resolve(
      '/audit/skipped/not-a-uuid',
      const SessionState(isActive: true, isSetupComplete: true),
    );
    expect(decision.kind, RouteDecisionKind.notFound);
  });

  testWidgets('valid Today route shows accessible daily list state', (
    tester,
  ) async {
    final semantics = tester.ensureSemantics();
    try {
      final client = FakeCoreApiClient()
        ..respondWith<Object?>(
          '/v1/settings',
          ApiResult<Object?>.success({'timezone': 'Asia/Jakarta'}),
        )
        ..respondWith<Object?>(
          '/v1/daily-lists/2026-10-22',
          ApiResult<Object?>.success(<String, Object?>{
            'items': <Object?>[
              <String, Object?>{
                'id': paperId,
                'arxiv_id': '2501.00001',
                'title': 'Accessible paper',
                'authors': <String>['A. Author'],
                'abstract_en': 'Abstract.',
                'status': 'PENDING_TRIAGE',
                'version': 1,
                'updated_at': '2026-08-17T00:00:00Z',
              },
            ],
          }),
        );
      final repository = CoreWorkflowRepository(
        client: client,
        nowUtc: () => DateTime.utc(2026, 10, 21, 18),
        metadataFactory: ({String? idempotencyKey}) =>
            const ApiRequestMetadata(correlationId: 'corr-nav'),
      );

      await tester.pumpWidget(
        MaterialApp(
          home: CoreTodayWorkflowScreen(
            repository: repository,
            onTriageRequested: (_) {},
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(
        find.byKey(const ValueKey('today-daily-offers-summary')),
        findsOneWidget,
      );
      final summary = find.byKey(const ValueKey('today-daily-offers-summary'));
      expect(
        find.descendant(of: summary, matching: find.text('1')),
        findsOneWidget,
      );
      expect(
        find.descendant(
          of: summary,
          matching: find.text('paper offered today'),
        ),
        findsOneWidget,
      );
      expect(tester.takeException(), isNull);
    } finally {
      semantics.dispose();
    }
  });

  testWidgets('primary shell preserves tab state through IndexedStack', (
    tester,
  ) async {
    await tester.pumpWidget(
      MaterialApp(
        home: PrimaryNavigationShell(
          currentPath: AppRoutes.today,
          onNotificationsRequested: () {},
          tabs: const <Widget>[
            _CounterTab(label: 'today'),
            _CounterTab(label: 'pending'),
            SizedBox.shrink(),
            SizedBox.shrink(),
          ],
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.byType(IndexedStack), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('increment-today')));
    await tester.pump();
    expect(find.text('today:1'), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('primary-tab-pending')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('primary-tab-today')));
    await tester.pumpAndSettle();

    expect(find.text('today:1'), findsOneWidget);
    expect(find.text('today:0'), findsNothing);
  });

  testWidgets('primary top bar retains notifications without extra entries', (
    tester,
  ) async {
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          appBar: PrimaryTopBar(
            title: const Text('Today'),
            onNotificationsRequested: () {},
          ),
        ),
      ),
    );

    expect(find.byKey(const ValueKey('notification-bell')), findsOneWidget);
    expect(find.byKey(const ValueKey('explore-entry')), findsNothing);
  });

  testWidgets(
    'floating dock shows Activity and preserves wide rail navigation',
    (tester) async {
      tester.view.physicalSize = const Size(1200, 1000);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(
        MaterialApp(
          home: PrimaryNavigationShell(
            currentPath: AppRoutes.today,
            onNotificationsRequested: () {},
            tabs: const <Widget>[
              _CounterTab(label: 'today'),
              _CounterTab(label: 'activity'),
              _CounterTab(label: 'library'),
              _CounterTab(label: 'settings'),
            ],
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.byType(NavigationRail), findsOneWidget);
      expect(find.text('Activity'), findsOneWidget);
      expect(find.byKey(const ValueKey('primary-floating-dock')), findsNothing);
      await tester.tap(find.text('Activity'));
      await tester.pumpAndSettle();
      expect(find.text('activity:0'), findsOneWidget);

      tester.view.physicalSize = const Size(400, 900);
      await tester.pumpAndSettle();
      expect(
        find.byKey(const ValueKey('primary-floating-dock')),
        findsOneWidget,
      );
      final dock = tester.widget<Container>(
        find.byKey(const ValueKey('primary-floating-dock')),
      );
      expect(dock.margin, const EdgeInsets.symmetric(horizontal: 16));
      final decoration = dock.decoration! as BoxDecoration;
      expect(decoration.borderRadius, BorderRadius.circular(24));
      expect(find.byKey(const ValueKey('primary-tab-pending')), findsOneWidget);
    },
  );
}

/// Tab uji dengan penghitung internal untuk membuktikan state tidak direset antar perpindahan.
class _CounterTab extends StatefulWidget {
  const _CounterTab({required this.label});

  final String label;

  @override
  State<_CounterTab> createState() => _CounterTabState();
}

class _CounterTabState extends State<_CounterTab> {
  int _count = 0;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Column(
        children: <Widget>[
          Text('${widget.label}:$_count'),
          ElevatedButton(
            key: ValueKey('increment-${widget.label}'),
            onPressed: () => setState(() => _count++),
            child: Text('increment-${widget.label}'),
          ),
        ],
      ),
    );
  }
}
