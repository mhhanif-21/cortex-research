// Purpose: verify route guard safety and accessible baseline surfaces.

import 'package:flutter_test/flutter_test.dart';
import 'package:flutter/material.dart';

import 'package:cortex_research_client/app.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';

void main() {
  final guard = RouteGuard();
  const ownedId = '11111111-1111-1111-1111-111111111111';
  const foreignId = '22222222-2222-2222-2222-222222222222';

  test('unauthenticated protected route redirects to login', () {
    final decision = guard.resolve(
      AppRoutes.today,
      const SessionState(isActive: false),
    );

    expect(decision.kind, RouteDecisionKind.redirect);
    expect(decision.path, AppRoutes.login);
  });

  test('cross-scope report route becomes generic not-found', () {
    final decision = guard.resolve(
      AppRoutes.report(foreignId),
      const SessionState(isActive: true, scopedResourceIds: {ownedId}),
    );

    expect(decision.kind, RouteDecisionKind.notFound);
    expect(decision.path, '/not-found');
  });

  testWidgets('valid Today route shows accessible daily list state', (
    tester,
  ) async {
    final semantics = tester.ensureSemantics();
    try {
      await tester.pumpWidget(
        const CortexResearchApp(
          session: SessionState(isActive: true),
          initialPath: AppRoutes.today,
        ),
      );

      await tester.pumpAndSettle();
      expect(find.text('Hari Ini'), findsWidgets);
      expect(find.text('Daftar paper hari ini'), findsOneWidget);
      expect(
        tester
            .getSemantics(find.byKey(const ValueKey('today-sync-message')))
            .label,
        contains('Sinkronisasi selesai'),
      );
    } finally {
      semantics.dispose();
    }
  });
}
