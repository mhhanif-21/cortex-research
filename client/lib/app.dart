// Purpose: menyediakan shell aplikasi Flutter dan batas rute bernama terpusat.
// Setiap rute terlindungi diselesaikan RouteGuard memakai sesi autentikasi/penyiapan sebelum layarnya dibuat.

import 'dart:async';

import 'package:flutter/material.dart';

import 'core/theme/app_theme.dart';
import 'core/auth/auth_recovery_link_receiver.dart';
import 'core/auth/supabase_auth.dart';
import 'features/auth/recovery_password_screen.dart';
import 'core/theme/app_appearance_scope.dart';
import 'core/theme/startup_appearance.dart';
import 'features/auth/change_password_screen.dart';
import 'features/auth/core_auth_repository.dart';
import 'features/audit/audit_screen.dart';
import 'features/audit/audit_skipped_detail_screen.dart';
import 'features/audit/skipped_papers_port.dart';
import 'features/core_workflows/core_workflow_screens.dart';
import 'features/help/help_about_screen.dart';
import 'features/help/help_article_screen.dart';
import 'features/help/help_faq_screen.dart';
import 'features/help/help_guide_screen.dart';
import 'features/help/help_home_screen.dart';
import 'features/help/help_privacy_policy_screen.dart';
import 'features/system/access_revoked_screen.dart';
import 'features/system/not_found_screen.dart';
import 'features/system/runtime_gate_port.dart';
import 'features/system/runtime_gate_view.dart';
import 'features/system/service_error_screen.dart';
import 'features/library/library_screen.dart';
import 'features/library/library_view_model.dart';
import 'features/notifications/notification_badge.dart';
import 'features/notifications/notification_deeplink.dart';
import 'features/notifications/notification_inbox_screen.dart';
import 'features/onboarding/onboarding_controller.dart';
import 'features/onboarding/profile_recovery_screen.dart';
import 'features/onboarding/onboarding_screen.dart';
import 'features/onboarding/onboarding_welcome_screen.dart';
import 'features/onboarding/welcome_progress_store.dart';
import 'features/format_studio/format_manager_screen.dart';
import 'features/format_studio/format_detail_screen.dart';
import 'features/format_studio/studio_room_screen.dart';
import 'features/format_studio/studio_preview_screen.dart';
import 'features/format_studio/studio_review_screen.dart';
import 'features/explore/explore_models.dart';
import 'features/core_workflows/core_workflow_repository.dart';
import 'core/ui/app_overlays.dart';
import 'core/api/request_ids.dart';
import 'features/report_formats/report_format_reference.dart';
import 'features/explore/explore_screen.dart';
import 'features/explore/explore_view_model.dart';
import 'features/pending/pending_screen.dart';
import 'features/pending/pending_view_model.dart';
import 'features/reader/reader_models.dart';
import 'features/reader/reader_preferences.dart';
import 'features/reader/reader_screen.dart';
import 'features/reader/reader_external_links.dart';
import 'features/reader/reader_view_model.dart';
import 'features/reader/v2_report_reader_repository.dart';
import 'features/report_pipeline/report_generation_screen.dart';
import 'features/report_pipeline/report_generation_view_model.dart';
import 'features/report_pipeline/report_pipeline_api.dart';
import 'features/report_pipeline/report_pipeline_models.dart';
import 'features/settings/settings_account_screen.dart';
import 'features/settings/settings_workflow_screen.dart';
import 'features/today/daily_list_history_screen.dart';
import 'features/today/daily_list_selection_screen.dart';
import 'features/today/today_dashboard_screen.dart';
import 'core/navigation/app_routes.dart';
import 'core/navigation/primary_navigation.dart';
import 'core/runtime/production_client_runtime.dart';
import 'core/widgets/primary_navigation_shell.dart';
import 'core/widgets/status_view.dart';

part 'app_route_surface.dart';
part 'app_format_studio.dart';
part 'app_session_binding.dart';
part 'app_appearance_binding.dart';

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
    this.runtimeConfigurationError,
    this.loginGateMessage,
    this.appearanceStore,
    this.initialAppearance = const AppAppearancePreferences(),
    this.welcomeProgressStore,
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
  final String? runtimeConfigurationError;
  final String? loginGateMessage;
  final AppAppearanceStore? appearanceStore;
  final AppAppearancePreferences initialAppearance;
  final WelcomeProgressStore? welcomeProgressStore;

  @override
  State<CortexResearchApp> createState() => _CortexResearchAppState();
}

class _CortexResearchAppState extends State<CortexResearchApp> {
  late SessionState _session;
  late final WelcomeProgressStore _welcomeProgress;
  late ReaderPreferencesStore _readerPreferences;
  late final ReaderRepository _legacyReaderRepository;
  NotificationBadgeController? _notificationBadge;
  AppAppearanceStore? _appearanceStore;
  bool _ownsAppearanceStore = false;
  bool _appearanceRestored = false;
  late AppAppearancePreferences _fallbackAppearance;
  final _startupAppearance = const StartupAppearanceStore();
  final _navigatorKey = GlobalKey<NavigatorState>();
  int? _boundGeneration;
  final _recoveryLinks = AuthRecoveryLinkReceiver();

  /// Menyegarkan theme MaterialApp setelah preferensi berhasil disimpan.
  void _appearanceChanged() {
    if (mounted) {
      _appearanceRestored = true;
      final preferences = _appearanceStore?.preferences;
      if (preferences != null) unawaited(_startupAppearance.save(preferences));
      setState(() {});
    }
  }

  @override
  void initState() {
    super.initState();
    _session = widget.session;
    _fallbackAppearance = widget.initialAppearance;
    _welcomeProgress =
        widget.welcomeProgressStore ?? FlutterSecureWelcomeProgressStore();
    _bindAccountState();
    widget.productionRuntime?.addListener(_runtimeChanged);
    unawaited(_recoveryLinks.start(_handleRecoveryLink));
    _legacyReaderRepository =
        widget.legacyReaderRepository ??
        widget.productionRuntime?.readerRepository ??
        UnavailableReaderRepository();
  }

  @override
  void dispose() {
    _recoveryLinks.dispose();
    widget.productionRuntime?.removeListener(_runtimeChanged);
    _readerPreferences.dispose();
    _notificationBadge?.dispose();
    _releaseAppearance();
    super.dispose();
  }

  NotificationBadgeController? get _notificationBadgeController {
    final runtime = widget.productionRuntime;
    if (runtime == null) return null;
    final existing = _notificationBadge;
    if (existing != null) return existing;
    final controller = NotificationBadgeController(
      repository: runtime.notificationRepository,
    );
    _notificationBadge = controller;
    unawaited(controller.refresh());
    return controller;
  }

  /// Membuka inbox lalu menyegarkan lencana unread dari hasil baca terbaru.
  Future<void> _openNotifications(BuildContext context) async {
    await Navigator.of(context).pushNamed(AppRoutes.notifications);
    await _notificationBadge?.refresh();
  }

  /// Mengakhiri sesi nyata lalu mengembalikan pengguna ke halaman masuk.
  Future<void> _signOut() async {
    await widget.productionRuntime?.auth.signOut();
  }

  /// Membuang state akun lama dan menutup seluruh rute saat sesi ditolak.
  void _runtimeChanged() {
    if (!mounted) return;
    final runtime = widget.productionRuntime!;
    if (_boundGeneration == runtime.auth.accountGeneration) return;
    final generation = runtime.auth.accountGeneration;
    final hadAccess = _session.isActive;
    setState(() {
      _session = const SessionState(isActive: false, isSetupComplete: false);
      _bindAccountState(replace: true);
    });
    if (!runtime.auth.isSignedIn || hadAccess) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted ||
            widget.productionRuntime != runtime ||
            runtime.auth.accountGeneration != generation) {
          return;
        }
        final navigator = _navigatorKey.currentState;
        if (runtime.auth.accessRevoked) {
          navigator?.pushAndRemoveUntil(
            MaterialPageRoute<void>(
              builder: (_) => AccessRevokedScreen(
                onSignOut: () => navigator.pushNamedAndRemoveUntil(
                  AppRoutes.login,
                  (_) => false,
                ),
              ),
            ),
            (_) => false,
          );
        } else {
          navigator?.pushNamedAndRemoveUntil(AppRoutes.login, (_) => false);
        }
      });
    }
  }

  @override
  void didUpdateWidget(CortexResearchApp oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.productionRuntime != widget.productionRuntime) {
      oldWidget.productionRuntime?.removeListener(_runtimeChanged);
      widget.productionRuntime?.addListener(_runtimeChanged);
      _bindAccountState(replace: true);
    }
    if (oldWidget.session != widget.session) {
      _session = widget.session;
    }
    if (oldWidget.session != widget.session ||
        oldWidget.productionRuntime != widget.productionRuntime ||
        oldWidget.appearanceStore != widget.appearanceStore) {
      _bindAppearance();
    }
  }

  @override
  Widget build(BuildContext context) {
    final preferences = _appearanceRestored
        ? (_appearanceStore?.preferences ?? _fallbackAppearance)
        : _fallbackAppearance;
    return AppAppearanceScope(
      store: _appearanceStore,
      child: MaterialApp(
        navigatorKey: _navigatorKey,
        title: 'Cortex Research',
        theme: AppTheme.forPreferences(
          preferences.copyWith(themeMode: AppThemeMode.light),
        ),
        darkTheme: AppTheme.forPreferences(
          preferences.copyWith(themeMode: AppThemeMode.dark),
        ),
        themeMode: preferences.themeMode == AppThemeMode.light
            ? ThemeMode.light
            : ThemeMode.dark,
        initialRoute: widget.initialPath,
        navigatorObservers: widget.navigatorObservers,
        onGenerateRoute: _generateRoute,
      ),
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
        settings: RouteSettings(name: path, arguments: settings.arguments),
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

  /// Mengambil kemampuan format hanya dari adaptor laporan yang mendukungnya.
  ReportFormatsApi? get _reportFormatsApi {
    final api = _reportPipelineApi;
    return api is ReportFormatsApi ? api as ReportFormatsApi : null;
  }

  ReportRequestMetadataFactory? get _reportRequestMetadataFactory =>
      widget.reportRequestMetadataFactory ?? widget.productionRuntime?.metadata;

  /// Memverifikasi ulang profil tanpa membuang sesi atau menerima hasil akun lama.
  Future<LoginResult> _retryProfile() async {
    final runtime = widget.productionRuntime;
    final generation = runtime?.auth.accountGeneration;
    final repository =
        runtime?.onboardingRepository ?? widget.onboardingRepository;
    if (repository == null) return const LoginResult.unavailable();
    final result = await repository.restoreSession();
    if (!mounted ||
        runtime != widget.productionRuntime ||
        generation != runtime?.auth.accountGeneration) {
      return const LoginResult.sessionExpired();
    }
    if (runtime != null) runtime.sessionBootstrap = result;
    setState(() {
      _session =
          runtime?.sessionState ??
          _session.copyWith(
            isSetupComplete: result.isReady,
            allowServerScopedResources: result.isReady,
          );
    });
    if (result.isReady) {
      final destination = await _loginDestination();
      if (mounted && generation == runtime?.auth.accountGeneration) {
        _navigatorKey.currentState?.pushNamedAndRemoveUntil(
          destination,
          (_) => false,
        );
      }
    }
    return result;
  }

  Widget _buildLogin(BuildContext context) {
    if (_session.isActive && !_session.isSetupComplete) {
      return ProfileRecoveryScreen(
        onRetry: _retryProfile,
        message:
            widget.loginGateMessage ??
            'Owner profile not yet configured. Contact the app operator.',
      );
    }
    if (widget.productionRuntime == null &&
        widget.onboardingRepository == null) {
      return _configurationUnavailable();
    }
    final auth = widget.productionRuntime?.auth;
    return OnboardingScreen(
      controller: OnboardingController(
        repository:
            widget.productionRuntime?.onboardingRepository ??
            widget.onboardingRepository ??
            UnavailableOnboardingRepository(),
      ),
      authRepository: auth == null
          ? null
          : CoreAuthRepository(
              auth: auth,
              recovery: widget.productionRuntime?.recovery,
            ),
      onAuthenticated: () => _finishLogin(context),
    );
  }

  Widget _buildPrimaryArea(BuildContext context, String path) {
    return RuntimeGateView(
      port: const UnavailableRuntimeGatePort(),
      onSignOut: () => unawaited(_signOut()),
      child: PrimaryNavigationShell(
        key: ValueKey(widget.productionRuntime?.auth.accountGeneration),
        currentPath: path,
        tabs: _primaryTabs(context),
        onNotificationsRequested: () => unawaited(_openNotifications(context)),
        notificationBadge: _notificationBadgeController,
      ),
    );
  }

  /// Membangun tab Today, Activity, Library, dan Settings untuk shell IndexedStack.
  List<Widget> _primaryTabs(BuildContext context) {
    final runtime = widget.productionRuntime!;
    return <Widget>[
      TodayDashboardScreen(
        repository: runtime.workflowRepository,
        onTriageRequested: (paperId) =>
            Navigator.of(context).pushNamed(AppRoutes.triage(paperId)),
        onExploreRequested: () => openExplore(context),
        onNotificationsRequested: () => unawaited(_openNotifications(context)),
      ),
      PendingScreen(
        viewModel: PendingViewModel(repository: runtime.pendingRepository),
        onReportGenerationRequested: (paperId, jobId) => Navigator.of(
          context,
        ).pushNamed(AppRoutes.reportGenerate(paperId), arguments: jobId),
        onNotificationsRequested: () => unawaited(_openNotifications(context)),
      ),
      LibraryScreen(
        formatRepository: runtime.studioRepository,
        onGenerateReferenceRequested: (paperId, reference) =>
            _generateReference(context, runtime, paperId, reference),
        onCreateFormat: () async {
          await Navigator.of(context).pushNamed(AppRoutes.createFormat);
        },
        viewModel: LibraryViewModel(repository: runtime.libraryRepository),
        reportFormatsApi: _reportFormatsApi,
        reportMetadataFactory: _reportRequestMetadataFactory,
        onGenerateFormatRequested: (paperId, pipelineVersion) =>
            _generateAnotherFormat(context, paperId, pipelineVersion),
        onExploreRequested: () => openExplore(context),
        onNotificationsRequested: () => unawaited(_openNotifications(context)),
      ),
      CoreSettingsWorkflowScreen(
        onMyFormats: () => Navigator.of(context).pushNamed(AppRoutes.formats),
        formatRepository: runtime.studioRepository,
        onCreateFormat: () async {
          await Navigator.of(context).pushNamed(AppRoutes.createFormat);
        },
        repository: runtime.settingsWorkflowRepository,
        loadAccountEmail: runtime.auth.loadAccountEmail,
        onHelp: () => Navigator.of(context).pushNamed(AppRoutes.help),
        onAbout: () => Navigator.of(context).pushNamed(AppRoutes.helpAbout),
        readerPreferences: _readerPreferences,
        onExploreRequested: () => openExplore(context),
        onNotificationsRequested: () => unawaited(_openNotifications(context)),
        onAccountRequested: () =>
            Navigator.of(context).pushNamed(AppRoutes.settingsAccount),
        onSignOutRequested: () => unawaited(_signOut()),
      ),
    ];
  }

  ReportGenerationState? _initialJob(String paperId, Object? arguments) {
    if (arguments is ReportGenerationState && arguments.paperId == paperId) {
      return arguments;
    }
    final jobId = arguments is String && arguments.trim().isNotEmpty
        ? arguments.trim()
        : null;
    if (jobId == null) return null;
    return ReportGenerationState(
      jobId: jobId,
      paperId: paperId,
      pipelineVersion: htmlSinglePaperV2,
      status: ReportGenerationStatus.queued,
    );
  }

  /// Membuka generasi laporan dengan format yang dipilih pengguna secara eksplisit.
  void _generateAnotherFormat(
    BuildContext context,
    String paperId,
    String pipelineVersion,
  ) {
    Navigator.of(context).pushNamed(
      AppRoutes.reportGenerate(paperId),
      arguments: _AutoStartReport(pipelineVersion: pipelineVersion),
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

  Future<void> _finishLogin(BuildContext context) async {
    final generation = widget.productionRuntime?.auth.accountGeneration;
    setState(() {
      _session = _session.copyWith(
        isActive: true,
        isSetupComplete: true,
        allowServerScopedResources: widget.productionRuntime != null,
      );
      _bindAppearance();
    });
    final destination = await _loginDestination();
    if (!context.mounted ||
        !_session.isActive ||
        generation != widget.productionRuntime?.auth.accountGeneration) {
      return;
    }
    Navigator.of(context).pushNamedAndRemoveUntil(destination, (_) => false);
  }

  /// Menentukan tujuan setelah login: wizard onboarding atau Today.
  Future<String> _loginDestination() async {
    final accountId = widget.productionRuntime?.auth.userId;
    if (accountId == null || accountId.trim().isEmpty) {
      return AppRoutes.today;
    }
    final completed = await _welcomeProgress.isCompleted(accountId);
    return completed ? AppRoutes.today : AppRoutes.welcome;
  }

  String _titleFor(String path) {
    if (path == AppRoutes.today) return 'Home';
    if (path == AppRoutes.library) return 'Library';
    if (path == AppRoutes.pending) return 'Activity';
    if (path == AppRoutes.settings) return 'Settings';
    if (path == AppRoutes.notifications) return 'Notifications';
    if (path == AppRoutes.explore) return 'Explore';
    return 'Cortex Research';
  }

  Widget _configurationUnavailable() {
    return Scaffold(
      body: StatusView(
        key: const ValueKey('production-config-unavailable'),
        label: 'Production configuration not ready',
        message:
            widget.runtimeConfigurationError ??
            'Server connection configuration required. Contact your administrator.',
        icon: Icons.settings_outlined,
      ),
    );
  }
}

/// Menandai generasi otomatis dengan pilihan format yang opsional.
class _AutoStartReport {
  const _AutoStartReport({this.pipelineVersion});

  final String? pipelineVersion;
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
