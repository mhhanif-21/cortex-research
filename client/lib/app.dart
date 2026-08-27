// Purpose: provide the Flutter app shell and centralized named-route boundary.
// Security boundary: every protected route is resolved by RouteGuard using the
// current authenticated/setup session before its screen is constructed.

import 'package:flutter/material.dart';

import 'features/onboarding/onboarding_controller.dart';
import 'features/onboarding/onboarding_screen.dart';
import 'features/notifications/notification_repository.dart';
import 'features/notifications/notification_screen.dart';
import 'features/notifications/notification_view_model.dart';
import 'features/library/library_models.dart';
import 'features/library/library_screen.dart';
import 'features/library/library_view_model.dart';
import 'features/pending/pending_models.dart';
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
import 'features/settings/settings_controller.dart';
import 'features/settings/settings_models.dart';
import 'features/settings/settings_screen.dart';
import 'features/today/today_repository.dart';
import 'features/today/today_models.dart';
import 'features/today/today_screen.dart';
import 'features/today/today_view_model.dart';
import 'features/triage/triage_models.dart';
import 'features/triage/triage_screen.dart';
import 'features/triage/triage_view_model.dart';
import 'core/navigation/app_routes.dart';
import 'core/widgets/status_view.dart';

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
  });

  final SessionState session;
  final String initialPath;
  final List<NavigatorObserver> navigatorObservers;
  final ReportPipelineApi? reportPipelineApi;
  final ReportRequestMetadataFactory? reportRequestMetadataFactory;
  final Uri? reportAssetBaseUri;
  final ReaderRepository? legacyReaderRepository;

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
    _notificationRepository = FakeNotificationRepository();
    _readerPreferences = ReaderPreferencesStore(
      repository: FakeReaderPreferencesRepository(),
    );
    _legacyReaderRepository =
        widget.legacyReaderRepository ?? FakeReaderRepository();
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
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(seedColor: const Color(0xFF31473A)),
        useMaterial3: true,
      ),
      initialRoute: widget.initialPath,
      navigatorObservers: widget.navigatorObservers,
      onGenerateRoute: _generateRoute,
    );
  }

  Route<void> _generateRoute(RouteSettings settings) {
    final path = settings.name ?? '/not-found';
    final decision = RouteGuard().resolve(path, _session);
    return MaterialPageRoute<void>(
      settings: RouteSettings(
        name: decision.kind == RouteDecisionKind.allow ? path : decision.path,
      ),
      builder: (context) => _buildRouteSurface(context, path, decision),
    );
  }

  Widget _buildRouteSurface(
    BuildContext context,
    String path,
    RouteDecision decision,
  ) {
    if (decision.kind == RouteDecisionKind.redirect) {
      return const Scaffold(
        body: StatusView(
          label: 'Onboarding required',
          message: 'Sign in or complete onboarding to continue.',
          icon: Icons.login,
        ),
      );
    }
    if (decision.kind == RouteDecisionKind.notFound) {
      return const Scaffold(
        body: StatusView(
          label: 'Not found',
          message: 'This resource is unavailable.',
          icon: Icons.search_off,
        ),
      );
    }
    if (decision.path == AppRoutes.onboarding) {
      return OnboardingScreen(
        controller: OnboardingController(
          repository: FakeOnboardingRepository(),
        ),
        onSetupCompleted: () => _finishOnboarding(context),
      );
    }
    if (decision.path == AppRoutes.settings) {
      final initial = const SettingsSnapshot(
        timezone: 'Asia/Jakarta',
        fetchTime: '08:00',
        notificationTime: '09:00',
        goal: 'Memahami perkembangan riset AI',
        topic: 'agentic AI',
        category: 'machine-learning',
        trainingHelp: true,
      );
      return SettingsScreen(
        controller: SettingsController(
          repository: FakeSettingsRepository(saved: initial),
          initial: initial,
        ),
        readerPreferences: _readerPreferences,
      );
    }
    if (decision.path == AppRoutes.notifications) {
      return NotificationScreen(
        viewModel: NotificationViewModel(repository: _notificationRepository),
        session: _session,
      );
    }
    if (decision.path == AppRoutes.accessRevoked) {
      return const Scaffold(
        body: StatusView(
          label: 'Access revoked',
          message: 'Workspace access is no longer available.',
          icon: Icons.lock_outline,
        ),
      );
    }
    if (path.startsWith('/export/')) {
      return const Scaffold(
        body: StatusView(
          label: 'Export ready',
          message: 'The export is available after authorization.',
          icon: Icons.download_done,
        ),
      );
    }
    if (path == AppRoutes.today) {
      return TodayScreen(
        viewModel: TodayViewModel(repository: FakeTodayRepository()),
      );
    }
    if (path == AppRoutes.pending) {
      return PendingScreen(
        viewModel: PendingViewModel(repository: FakePendingRepository()),
      );
    }
    if (path == AppRoutes.library) {
      return LibraryScreen(
        viewModel: LibraryViewModel(repository: FakeLibraryRepository()),
      );
    }
    if (path.startsWith(AppRoutes.reportGenerationPrefix)) {
      final paperId = path.substring(AppRoutes.reportGenerationPrefix.length);
      if (!_hasReportPipelineConnection) {
        return const Scaffold(
          body: StatusView(
            label: 'Core API unavailable',
            message:
                'Koneksi report v2 belum dikonfigurasi untuk aplikasi ini.',
            icon: Icons.cloud_off_outlined,
          ),
        );
      }
      return ReportGenerationScreen(
        viewModel: ReportGenerationViewModel(
          paperId: paperId,
          api: widget.reportPipelineApi!,
          metadataFactory: widget.reportRequestMetadataFactory!,
        ),
      );
    }
    if (path.startsWith('/reports/')) {
      final reportId = path.substring('/reports/'.length);
      return ReaderScreen(
        viewModel: ReaderViewModel(
          repository: _readerRepository(),
          reportId: reportId,
          preferencesStore: _readerPreferences,
        ),
      );
    }
    if (path.startsWith('/today/triage/')) {
      final paperId = path.substring('/today/triage/'.length);
      final paper = TodayFixtures.papers().cast<DailyPaper?>().firstWhere(
        (candidate) => candidate?.id == paperId,
        orElse: () => null,
      );
      if (paper == null) {
        return const Scaffold(
          body: StatusView(
            label: 'Paper tidak ditemukan',
            message: 'Paper tidak tersedia dalam ruang kerja ini.',
            icon: Icons.search_off,
          ),
        );
      }
      return TriageScreen(
        viewModel: TriageViewModel(
          paper: paper,
          outbox: FakeTriageOutbox(),
          trainingHelpEnabled: true,
        ),
        onReportGenerationRequested: _hasReportPipelineConnection
            ? (acceptedPaperId) => Navigator.of(
                context,
              ).pushNamed(AppRoutes.reportGenerate(acceptedPaperId))
            : null,
      );
    }
    return Scaffold(
      appBar: AppBar(title: Text(_titleFor(path))),
      body: StatusView(
        label: 'Ready',
        message: 'The $path baseline is ready for the next task.',
        icon: Icons.check_circle_outline,
      ),
    );
  }

  bool get _hasReportPipelineConnection =>
      widget.reportPipelineApi != null &&
      widget.reportRequestMetadataFactory != null;

  ReaderRepository _readerRepository() {
    if (!_hasReportPipelineConnection) return _legacyReaderRepository;
    return CoreV2ReaderRepository(
      legacyRepository: _legacyReaderRepository,
      api: widget.reportPipelineApi!,
      metadataFactory: widget.reportRequestMetadataFactory!,
      assetBaseUri: widget.reportAssetBaseUri,
    );
  }

  void _finishOnboarding(BuildContext context) {
    setState(() {
      _session = _session.copyWith(isActive: true, isSetupComplete: true);
    });
    Navigator.of(context).pushReplacementNamed(AppRoutes.today);
  }

  String _titleFor(String path) {
    if (path == AppRoutes.today) return 'Today';
    if (path == AppRoutes.library) return 'Library';
    if (path == AppRoutes.pending) return 'Pending';
    if (path == AppRoutes.settings) return 'Settings';
    if (path == AppRoutes.notifications) return 'Notifications';
    return 'Cortex Research';
  }
}
