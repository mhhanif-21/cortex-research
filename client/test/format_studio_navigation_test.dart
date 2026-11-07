/// Memastikan rute Studio dilindungi sesi dan identitas room yang valid.
library;

import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';

void main() {
  const room = '19a0059d-7429-404f-8b0f-96e015f10e92';
  const run = 'f2cef60a-c868-4256-bad6-ef2547abc896';
  test('Studio requires sign in and scoped room permission', () {
    final guard = RouteGuard();
    final path = AppRoutes.studioRoom(room);
    expect(
      guard.resolve(path, const SessionState(isActive: false)).path,
      AppRoutes.login,
    );
    expect(
      guard.resolve(path, const SessionState(isActive: true)).kind,
      RouteDecisionKind.notFound,
    );
    const scoped = SessionState(isActive: true, scopedResourceIds: {room});
    expect(guard.resolve(path, scoped).kind, RouteDecisionKind.allow);
    expect(
      guard.resolve(AppRoutes.studioPreview(room, run), scoped).kind,
      RouteDecisionKind.allow,
    );
    expect(
      guard.resolve(AppRoutes.studioPreview(room, 'bad'), scoped).kind,
      RouteDecisionKind.notFound,
    );
  });
  test('production server scope still requires completed account setup', () {
    final guard = RouteGuard();
    const session = SessionState(
      isActive: true,
      allowServerScopedResources: true,
    );
    expect(
      guard.resolve(AppRoutes.studioRoom(room), session).kind,
      RouteDecisionKind.allow,
    );
    expect(
      guard.resolve(AppRoutes.formats, session).kind,
      RouteDecisionKind.allow,
    );
    expect(
      guard
          .resolve(
            AppRoutes.studioRoom(room),
            session.copyWith(isSetupComplete: false),
          )
          .kind,
      isNot(RouteDecisionKind.allow),
    );
  });
}
