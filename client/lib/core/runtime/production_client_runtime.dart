// Purpose: menyusun runtime mobile produksi dari Core API terautentikasi dan repositori fitur yang dipakai shell aplikasi.
// Komposisi ini memiliki pengkabelan transport/sesi; layar fitur hanya menerima repositori bertipe tanpa kredensial penyedia.

import '../api/api_models.dart';
import '../api/authenticated_core_api_client.dart';
import '../api/http_core_api_client.dart';
import '../api/platform_transport_factory.dart';
import '../api/request_ids.dart';
import '../auth/supabase_auth.dart';
import '../auth/platform_session_store_factory.dart';
import '../navigation/app_routes.dart';
import 'client_runtime_config.dart';
import '../../features/library/core_library_repository.dart';
import '../../features/core_workflows/core_workflow_repository.dart';
import '../../features/notifications/core_notification_repository.dart';
import '../../features/notifications/notification_repository.dart';
import '../../features/onboarding/core_onboarding_repository.dart';
import '../../features/onboarding/onboarding_controller.dart';
import '../../features/pending/core_pending_repository.dart';
import '../../features/reader/core_reader_repository.dart';
import '../../features/reader/core_reader_preferences_repository.dart';
import '../../features/reader/reader_offline_store.dart';
import '../../features/reader/reader_preferences.dart';
import '../../features/report_pipeline/report_pipeline_api.dart';
import '../../features/settings/core_settings_repository.dart';
import '../../features/settings/core_settings_workflow_repository.dart';
import '../../features/today/core_today_repository.dart';
import '../../features/explore/core_explore_repository.dart';

class ProductionClientRuntime {
  ProductionClientRuntime._({
    required this.config,
    required this.auth,
    required this.sessionBootstrap,
    required this.reportPipelineApi,
    required this.todayRepository,
    required this.workflowRepository,
    required this.pendingRepository,
    required this.libraryRepository,
    required this.onboardingRepository,
    required this.settingsRepository,
    required this.settingsWorkflowRepository,
    required this.readerRepository,
    required this.notificationRepository,
    required this.readerPreferencesRepository,
    required this.exploreRepository,
  });

  static Future<ProductionClientRuntime?> create(
    ClientRuntimeConfig config,
  ) async {
    if (!config.isProductionReady ||
        config.coreApiUri == null ||
        config.supabaseUri == null) {
      return null;
    }

    final auth = SupabaseAuthSessionManager(
      anonKey: config.supabaseAnonKey,
      transport: createPlatformCoreHttpTransport(baseUri: config.supabaseUri!),
      store: createPlatformAuthSessionStore(),
    );
    await auth.restore();

    final authenticatedClient = AuthenticatedCoreApiClient(
      delegate: HttpCoreApiClient(
        transport: createPlatformCoreHttpTransport(baseUri: config.coreApiUri!),
      ),
      session: auth,
    );

    ApiRequestMetadata metadata({String? idempotencyKey}) {
      return ApiRequestMetadata(
        accessToken: auth.accessToken,
        correlationId: newCorrelationId(),
        idempotencyKey: idempotencyKey,
      );
    }

    final reportPipelineApi = CoreReportPipelineApi(
      client: authenticatedClient,
    );
    final todayRepository = CoreTodayRepository(
      client: authenticatedClient,
      metadataFactory: metadata,
    );
    final settingsRepository = CoreSettingsRepository(
      client: authenticatedClient,
      metadataFactory: metadata,
    );
    final onboardingRepository = CoreOnboardingRepository(
      auth: auth,
      client: authenticatedClient,
      metadataFactory: metadata,
    );
    final sessionBootstrap = await onboardingRepository.restoreSession();
    return ProductionClientRuntime._(
      config: config,
      auth: auth,
      sessionBootstrap: sessionBootstrap,
      reportPipelineApi: reportPipelineApi,
      todayRepository: todayRepository,
      workflowRepository: CoreWorkflowRepository(
        client: authenticatedClient,
        metadataFactory: metadata,
      ),
      pendingRepository: CorePendingRepository(
        client: authenticatedClient,
        reportApi: reportPipelineApi,
        metadataFactory: metadata,
      ),
      libraryRepository: CoreLibraryRepository(
        api: reportPipelineApi,
        metadataFactory: metadata,
      ),
      onboardingRepository: onboardingRepository,
      settingsRepository: settingsRepository,
      settingsWorkflowRepository: CoreSettingsWorkflowRepository(
        client: authenticatedClient,
        multipartClient: authenticatedClient,
        metadataFactory: metadata,
      ),
      readerRepository: CoreReaderRepository(
        api: reportPipelineApi,
        client: authenticatedClient,
        metadataFactory: metadata,
        assetBaseUri: config.coreApiUri,
        cacheStore: FileReaderCacheStore(),
        accountId: auth.userId,
      ),
      notificationRepository: CoreNotificationRepository(
        client: authenticatedClient,
        metadataFactory: metadata,
      ),
      readerPreferencesRepository: CoreReaderPreferencesRepository(
        client: authenticatedClient,
        metadataFactory: metadata,
      ),
      exploreRepository: CoreExploreRepository(
        client: authenticatedClient,
        metadataFactory: metadata,
      ),
    );
  }

  final ClientRuntimeConfig config;
  final SupabaseAuthSessionManager auth;
  final LoginResult sessionBootstrap;
  final CoreReportPipelineApi reportPipelineApi;
  final CoreTodayRepository todayRepository;
  final CoreWorkflowRepository workflowRepository;
  final CorePendingRepository pendingRepository;
  final CoreLibraryRepository libraryRepository;
  final CoreOnboardingRepository onboardingRepository;
  final CoreSettingsRepository settingsRepository;
  final CoreSettingsWorkflowRepository settingsWorkflowRepository;
  final CoreReaderRepository readerRepository;
  final NotificationRepository notificationRepository;
  final ReaderPreferencesRepository readerPreferencesRepository;
  final CoreExploreRepository exploreRepository;

  bool get isSignedIn => auth.isSignedIn;

  ApiRequestMetadata metadata({String? idempotencyKey}) {
    return ApiRequestMetadata(
      correlationId: newCorrelationId(),
      idempotencyKey: idempotencyKey,
    );
  }

  /// An authenticated session is not application-ready until Core confirms the
  /// pre-provisioned owner profile. This prevents the former setup wizard from
  /// becoming a client-side profile creation path.
  SessionState get sessionState => SessionState(
    isActive: isSignedIn,
    isSetupComplete: isSignedIn && sessionBootstrap.isReady,
    allowServerScopedResources: isSignedIn && sessionBootstrap.isReady,
  );

  String? get loginGateMessage {
    if (!isSignedIn || sessionBootstrap.isReady) return null;
    return sessionBootstrap.safeMessage;
  }
}

/// must not silently persist production preferences in process memory.
/// A later client synchronization task replaces this fail-closed port with an
/// encrypted durable implementation.
class UnavailableReaderPreferencesRepository
    implements ReaderPreferencesRepository {
  @override
  Future<ReaderPreferences> load() {
    throw StateError('Reader preferences durable storage is not configured.');
  }

  @override
  Future<ReaderPreferences> save(ReaderPreferences preferences) {
    throw StateError('Reader preferences durable storage is not configured.');
  }
}
