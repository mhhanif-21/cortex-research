// Purpose: mendefinisikan registri rute mobile yang diizinkan dan penjaga rute aman.
// Rute tidak valid, belum terautentikasi, atau lintas cakupan diselesaikan ke status aman generik tanpa mengungkap keberadaan sumber daya.

import '../api/request_ids.dart';

class AppRoutes {
  static const login = '/login';
  static const welcome = '/welcome';
  static const legacyOnboarding = '/onboarding';

  /// Retained as a source-compatible alias while all guard redirects now use
  /// the login-only route.
  static const onboarding = '/onboarding';
  static const today = '/today';
  static const pending = '/pending';
  static const library = '/library';
  static const settings = '/settings';
  static const settingsAccount = '/settings/account';
  static const settingsSources = '/settings/sources';
  static const settingsUsage = '/settings/usage';
  static const settingsLanguage = '/settings/language';
  static const changePassword = '/settings/change-password';
  static const help = '/help';
  static const helpGuide = '/help/guide';
  static const helpFaq = '/help/faq';
  static const helpAbout = '/help/about';
  static const helpPrivacy = '/help/privacy';
  static const helpFeedback = '/help/feedback';
  static const helpReportProblem = '/help/report-problem';
  static const helpData = '/help/data';
  static const systemMaintenance = '/system/maintenance';
  static const systemUpdateRequired = '/system/update-required';
  static const systemServiceError = '/system/service-error';
  static const notifications = '/notifications';
  static const manualArxiv = '/papers/manual';
  static const audit = '/audit';
  static const explore = '/explore';
  static const accessRevoked = '/access-revoked';
  static const reportGenerationPrefix = '/reports/generate/';

  static String report(String reportId) => '/reports/$reportId';

  static String reportGenerate(String paperId) =>
      '$reportGenerationPrefix$paperId';

  static String export(String jobId) => '/export/$jobId';

  static String auditSkippedDetail(String paperId) => '/audit/skipped/$paperId';

  static String triage(String paperId) => '/today/triage/$paperId';

  static String dailyListHistory(String date) => '/daily-lists/$date';

  static String dailyListSelection(String date) => '/daily-lists/$date/select';
}

class SessionState {
  const SessionState({
    required this.isActive,
    this.isSetupComplete = true,
    this.scopedResourceIds = const {},
    this.allowServerScopedResources = false,
  });

  final bool isActive;
  final bool isSetupComplete;

  /// Daftar resource id yang boleh diakses klien pada lingkup lokal maupun uji.
  final Set<String> scopedResourceIds;

  /// Menandakan penegakan cakupan resource dilakukan di sisi server. Pada
  /// runtime produksi, Core menurunkan tenant dari bearer token sehingga klien
  /// tidak pernah mengeja daftar resource; guard hanya meneruskan permintaan
  /// setelah sesi aktif dan profil termuat.
  final bool allowServerScopedResources;

  bool canAccess(String resourceId) => scopedResourceIds.contains(resourceId);

  SessionState copyWith({
    bool? isActive,
    bool? isSetupComplete,
    Set<String>? scopedResourceIds,
    bool? allowServerScopedResources,
  }) {
    return SessionState(
      isActive: isActive ?? this.isActive,
      isSetupComplete: isSetupComplete ?? this.isSetupComplete,
      scopedResourceIds: scopedResourceIds ?? this.scopedResourceIds,
      allowServerScopedResources:
          allowServerScopedResources ?? this.allowServerScopedResources,
    );
  }
}

enum RouteDecisionKind { allow, redirect, notFound }

class RouteDecision {
  const RouteDecision({required this.kind, required this.path});

  final RouteDecisionKind kind;
  final String path;
}

class RouteGuard {
  static final RegExp _reportRoute = RegExp('^/reports/($uuidPattern)\$');
  static final RegExp _reportGenerationRoute = RegExp(
    '^/reports/generate/($uuidPattern)\$',
  );
  static final RegExp _exportRoute = RegExp('^/export/($uuidPattern)\$');
  static final RegExp _triageRoute = RegExp('^/today/triage/($uuidPattern)\$');
  static final RegExp _auditSkippedRoute = RegExp(
    '^/audit/skipped/($uuidPattern)\$',
  );

  static const _settingsSubRoutes = <String>{
    AppRoutes.settingsAccount,
    AppRoutes.settingsSources,
    AppRoutes.settingsUsage,
    AppRoutes.settingsLanguage,
    AppRoutes.changePassword,
  };

  static const _helpRoutes = <String>{
    AppRoutes.help,
    AppRoutes.helpGuide,
    AppRoutes.helpFaq,
    AppRoutes.helpAbout,
    AppRoutes.helpPrivacy,
    AppRoutes.helpFeedback,
    AppRoutes.helpReportProblem,
    AppRoutes.helpData,
  };

  static const _systemRoutes = <String>{
    AppRoutes.systemMaintenance,
    AppRoutes.systemUpdateRequired,
    AppRoutes.systemServiceError,
  };

  static const _protectedRoutes = <String>{
    AppRoutes.today,
    AppRoutes.pending,
    AppRoutes.library,
    AppRoutes.settings,
    AppRoutes.notifications,
    AppRoutes.manualArxiv,
    AppRoutes.audit,
    AppRoutes.explore,
  };

  RouteDecision resolve(String path, SessionState session) {
    if (path == AppRoutes.legacyOnboarding) {
      return const RouteDecision(
        kind: RouteDecisionKind.redirect,
        path: AppRoutes.login,
      );
    }
    if (path == AppRoutes.login) {
      return const RouteDecision(
        kind: RouteDecisionKind.allow,
        path: AppRoutes.login,
      );
    }
    if (path == AppRoutes.accessRevoked) {
      return const RouteDecision(
        kind: RouteDecisionKind.allow,
        path: AppRoutes.accessRevoked,
      );
    }
    if (!session.isActive) {
      return const RouteDecision(
        kind: RouteDecisionKind.redirect,
        path: AppRoutes.login,
      );
    }
    if (path == AppRoutes.welcome) {
      return const RouteDecision(
        kind: RouteDecisionKind.allow,
        path: AppRoutes.welcome,
      );
    }
    if (session.isActive && session.isSetupComplete) {
      if (_protectedRoutes.contains(path)) {
        return RouteDecision(kind: RouteDecisionKind.allow, path: path);
      }
      if (_settingsSubRoutes.contains(path)) {
        return RouteDecision(kind: RouteDecisionKind.allow, path: path);
      }
      if (_helpRoutes.contains(path) || _systemRoutes.contains(path)) {
        return RouteDecision(kind: RouteDecisionKind.allow, path: path);
      }
      if (path.startsWith(AppRoutes.library)) {
        return const RouteDecision(
          kind: RouteDecisionKind.allow,
          path: AppRoutes.library,
        );
      }
      if (path.startsWith('/daily-lists/')) {
        return RouteDecision(kind: RouteDecisionKind.allow, path: path);
      }
      if (path.startsWith('/papers/')) {
        return const RouteDecision(
          kind: RouteDecisionKind.allow,
          path: AppRoutes.pending,
        );
      }
    }
    if (_protectedRoutes.contains(path)) {
      return const RouteDecision(
        kind: RouteDecisionKind.redirect,
        path: AppRoutes.login,
      );
    }
    final reportMatch = _reportRoute.firstMatch(path);
    final reportGenerationMatch = _reportGenerationRoute.firstMatch(path);
    final exportMatch = _exportRoute.firstMatch(path);
    final triageMatch = _triageRoute.firstMatch(path);
    final auditSkippedMatch = _auditSkippedRoute.firstMatch(path);
    final resourceId =
        reportMatch?.group(1) ??
        reportGenerationMatch?.group(1) ??
        exportMatch?.group(1) ??
        triageMatch?.group(1) ??
        auditSkippedMatch?.group(1);
    if (resourceId != null &&
        (session.canAccess(resourceId) ||
            (session.isActive && session.allowServerScopedResources))) {
      return RouteDecision(kind: RouteDecisionKind.allow, path: path);
    }
    return const RouteDecision(
      kind: RouteDecisionKind.notFound,
      path: '/not-found',
    );
  }
}
