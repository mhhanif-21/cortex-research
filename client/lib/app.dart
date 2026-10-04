// Purpose: provide the Flutter app shell and centralized named-route boundary.
// Security boundary: every protected route is resolved by RouteGuard using the
// current authenticated/setup session before its screen is constructed.

import 'dart:async';

import 'package:flutter/material.dart';

import 'core/theme/app_theme.dart';
import 'features/onboarding/onboarding_controller.dart';
import 'features/onboarding/onboarding_screen.dart';
import 'features/core_workflows/core_workflow_screens.dart';
import 'features/notifications/notification_models.dart';
import 'features/notifications/notification_repository.dart';
import 'features/notifications/notification_screen.dart';
import 'features/notifications/notification_view_model.dart';
import 'features/library/library_models.dart';
import 'features/library/library_screen.dart';
import 'features/library/library_view_model.dart';
import 'features/pending/pending_models.dart' hide ReportGenerationState;
import 'features/pending/pending_screen.dart';
import 'features/pending/pending_view_model.dart';
import 'features/reader/reader_models.dart';
import 'features/reader/reader_preferences.dart';
import 'features/reader/reader_screen.dart';
import 'features/reader/reader_view_model.dart';
import 'features/reader/v2_report_reader_repository.dart';
import 'features/report_pipeline/report_generation_screen.dart';
import 'features/report_pipeline/report_generation_view_model.dart';
import 'features/report_pipeline/report_pipeline_api.dart';
import 'features/report_pipeline/report_pipeline_models.dart';
import 'features/settings/settings_controller.dart';
import 'features/settings/settings_models.dart';
import 'features/settings/settings_screen.dart';
import 'features/settings/settings_workflow_screen.dart';
import 'features/today/today_repository.dart';
import 'features/today/today_models.dart';
import 'features/today/today_screen.dart';
import 'features/today/today_view_model.dart';
import 'features/today/daily_list_history_screen.dart';
import 'features/triage/triage_models.dart';
import 'features/triage/triage_screen.dart';
import 'features/triage/triage_view_model.dart';
import 'core/navigation/app_routes.dart';
import 'core/runtime/production_client_runtime.dart';
import 'core/widgets/primary_navigation_shell.dart';
import 'core/widgets/status_view.dart';
import 'features/explore/explore_screen.dart';
import 'features/explore/explore_view_model.dart';

part 'app_route_surface.dart';
class CortexResearchApp extends StatefulWidget {
  const CortexResearchApp({
    super.key,
    required this.session,
    this.initialPath = AppRoutes.today,
    this.navigatorObservers = const <NavigatorObserver>[],
    this.reportPipelineApi,
    this.reportRequestMetadataFactory,
    this.reportAssetBaseUri,
    this.legacyReaderRepository,
    this.productionRuntime,
    this.onboardingRepository,
    this.enableLocalFallback = true,
    this.runtimeConfigurationError,
    this.loginGateMessage,
  });

  final SessionState session;
  final String initialPath;
  final List<NavigatorObserver> navigatorObservers;
  final ReportPipelineApi? reportPipelineApi;
  final ReportRequestMetadataFactory? reportRequestMetadataFactory;
  final Uri? reportAssetBaseUri;
  final ReaderRepository? legacyReaderRepository;
  final ProductionClientRuntime? productionRuntime;
  final OnboardingRepository? onboardingRepository;
  final bool enableLocalFallback;
  final String? runtimeConfigurationError;
  final String? loginGateMessage;

  @override
  State<CortexResearchApp> createState() => _CortexResearchAppState();
}

class _CortexResearchAppState extends State<CortexResearchApp> {
  late SessionState _session;
  late final NotificationRepository _notificationRepository;
  late final ReaderPreferencesStore _readerPreferences;
  late final ReaderRepository _legacyReaderRepository;

  @override
  void initState() {
    super.initState();
    _session = widget.session;
    _notificationRepository =
        widget.productionRuntime?.notificationRepository ??
        (widget.enableLocalFallback
            ? FakeNotificationRepository()
            : UnavailableNotificationRepository());
    _readerPreferences = ReaderPreferencesStore(
      repository:
          widget.productionRuntime?.readerPreferencesRepository ??
          (widget.enableLocalFallback
              ? FakeReaderPreferencesRepository()
            : UnavailableReaderPreferencesRepository()),
    );
    unawaited(_readerPreferences.restore());
    _legacyReaderRepository =
        widget.legacyReaderRepository ??
        widget.productionRuntime?.readerRepository ??
        (widget.enableLocalFallback
            ? FakeReaderRepository()
            : UnavailableReaderRepository());
  }

  @override
  void didUpdateWidget(CortexResearchApp oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.session != widget.session) {
      _session = widget.session;
    }
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Cortex Research',
      theme: AppTheme.dark,
      darkTheme: AppTheme.dark,
      themeMode: ThemeMode.dark,
      initialRoute: widget.initialPath,
      navigatorObservers: widget.navigatorObservers,
      onGenerateRoute: _generateRoute,
    );
  }

  Route<void> _generateRoute(RouteSettings settings) {
    final path = settings.name ?? '/not-found';
    final decision = RouteGuard().resolve(path, _session);

    // Secondary (pushed) screens get iOS-style slide transition.
    final isSlideRoute =
        path == AppRoutes.notifications ||
        path == AppRoutes.explore ||
        path == AppRoutes.manualArxiv ||
        path == AppRoutes.audit ||
        path.startsWith('/today/triage/') ||
        path.startsWith('/reports/') ||
        path.startsWith('/daily-lists/');

    if (isSlideRoute && decision.kind == RouteDecisionKind.allow) {
      return slideRoute<void>(
        Builder(
          builder: (context) =>
              _buildRouteSurface(context, path, decision, settings.arguments),
        ),
        settings: RouteSettings(
          name: path,
          arguments: settings.arguments,
        ),
      );
    }

    return MaterialPageRoute<void>(
      settings: RouteSettings(
        name: decision.kind == RouteDecisionKind.allow ? path : decision.path,
      ),
      builder: (context) =>
          _buildRouteSurface(context, path, decision, settings.arguments),
    );
  }

  bool get _hasReportPipelineConnection =>
      _reportPipelineApi != null && _reportRequestMetadataFactory != null;

  ReportPipelineApi? get _reportPipelineApi =>
      widget.reportPipelineApi ?? widget.productionRuntime?.reportPipelineApi;

  ReportRequestMetadataFactory? get _reportRequestMetadataFactory =>
      widget.reportRequestMetadataFactory ?? widget.productionRuntime?.metadata;

  Widget _buildLogin(BuildContext context) {
    if (!widget.enableLocalFallback && widget.productionRuntime == null) {
      return _configurationUnavailable();
    }
    if (_session.isActive && !_session.isSetupComplete) {
      return _ProfileProvisioningError(
        message:
            widget.loginGateMessage ??
            'Owner profile not yet configured. Contact the app operator.',
      );
    }
    return OnboardingScreen(
      controller: OnboardingController(
        repository:
            widget.productionRuntime?.onboardingRepository ??
            widget.onboardingRepository ??
            UnavailableOnboardingRepository(),
      ),
      onAuthenticated: () => _finishLogin(context),
    );
  }

  Widget _buildPrimaryArea(
    BuildContext context,
    String path,
    Widget child,
  ) {
    return PrimaryNavigationShell(
      currentPath: path,
      onNotificationsRequested: () =>
          Navigator.of(context).push(
            slideRoute(
              NotificationScreen(
                viewModel: NotificationViewModel(
                  repository: _notificationRepository,
                ),
                session: _session,
              ),
            ),
          ),
      onExploreRequested: widget.productionRuntime == null
          ? null
          : () => Navigator.of(context).push(
                slideRoute(
                  ExploreScreen(
                    viewModel: ExploreViewModel(
                      repository: widget.productionRuntime!.exploreRepository,
                    ),
                  ),
                ),
              ),
      child: child,
    );
  }

  DailyPaper? _findPaper(String paperId) {
    if (!widget.enableLocalFallback && widget.productionRuntime == null) {
      return null;
    }
    if (widget.productionRuntime != null) return null;
    return TodayFixtures.papers().cast<DailyPaper?>().firstWhere(
      (candidate) => candidate?.id == paperId,
      orElse: () => null,
    );
  }

  ReportGenerationState? _initialJob(String paperId, Object? arguments) {
    final jobId = arguments is String && arguments.trim().isNotEmpty
        ? arguments.trim()
        : null;
    if (jobId == null) return null;
    return ReportGenerationState(
      jobId: jobId,
      paperId: paperId,
      pipelineVersion: htmlSinglePaperV2,
      status: ReportGenerationStatus.queued,
      updatedAt: DateTime.now().toUtc(),
    );
  }

  ReaderRepository _readerRepository() {
    if (widget.productionRuntime != null) {
      return widget.productionRuntime!.readerRepository;
    }
    if (!_hasReportPipelineConnection) return _legacyReaderRepository;
    return CoreV2ReaderRepository(
      legacyRepository: _legacyReaderRepository,
      api: _reportPipelineApi!,
      metadataFactory: _reportRequestMetadataFactory!,
      assetBaseUri: widget.reportAssetBaseUri,
    );
  }

  void _finishLogin(BuildContext context) {
    setState(() {
      _session = _session.copyWith(
        isActive: true,
        isSetupComplete: true,
        allowServerScopedResources: widget.productionRuntime != null,
      );
    });
    Navigator.of(context).pushNamedAndRemoveUntil(AppRoutes.today, (_) => false);
  }

  String _titleFor(String path) {
    if (path == AppRoutes.today) return 'Today';
    if (path == AppRoutes.library) return 'Library';
    if (path == AppRoutes.pending) return 'Pending';
    if (path == AppRoutes.settings) return 'Settings';
    if (path == AppRoutes.notifications) return 'Notifications';
    if (path == AppRoutes.explore) return 'Explore';
    return 'Cortex Research';
  }

  Widget _configurationUnavailable() {
    return Scaffold(
      body: Stack(
        children: [
          StatusView(
            label: 'Production configuration not ready',
            message:
                widget.runtimeConfigurationError ??
                'Server connection configuration required. Contact your administrator.',
            icon: Icons.settings_outlined,
          ),
          const SizedBox(
            width: 0,
            height: 0,
            child: Text(
              'Konfigurasi production belum siap',
              style: TextStyle(fontSize: 0, color: Colors.transparent),
            ),
          ),
        ],
      ),
    );
  }
}

class _ProfileProvisioningError extends StatelessWidget {
  const _ProfileProvisioningError({required this.message});

  final String message;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Stack(
        children: [
          StatusView(
            key: const ValueKey('profile-provisioning-error'),
            label: 'Profile not ready',
            message: message,
            icon: Icons.account_circle_outlined,
          ),
          const SizedBox(
            width: 0,
            height: 0,
            child: Text(
              'Profil belum siap',
              style: TextStyle(fontSize: 0, color: Colors.transparent),
            ),
          ),
        ],
      ),
    );
  }
}

class _AutoStartReport {
  const _AutoStartReport();
}

class UnavailableNotificationRepository implements NotificationRepository {
  @override
  Future<List<NotificationEvent>> load() async => const <NotificationEvent>[];

  @override
  Future<bool> persistBeforePush(
    NotificationEvent event, {
    required bool pushSucceeds,
  }) async => false;

  @override
  Future<void> markRead(String notificationId) async {}
}

class UnavailableReaderRepository implements ReaderRepository {
  @override
  Future<ReaderReport?> loadCached(String reportId) async => null;

  @override
  Future<ReaderRatingOutcome> rateReport({
    required String reportId,
    required int rating,
  }) async => ReaderRatingOutcome.failed();

  @override
  Future<ReaderDeleteOutcome> deleteReport(String reportId) async =>
      ReaderDeleteOutcome.failure();
}
