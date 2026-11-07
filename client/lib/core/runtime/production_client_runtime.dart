// Purpose: menyusun runtime mobile produksi dari Core API terautentikasi dan repositori fitur yang dipakai shell aplikasi.
// Komposisi ini memiliki pengkabelan transport/sesi; layar fitur hanya menerima repositori bertipe tanpa kredensial penyedia.

import 'dart:async';

import 'package:flutter/foundation.dart';

import '../api/api_models.dart';
import '../api/core_api_client.dart';
import '../api/reader_asset_loader.dart';
import '../api/authenticated_core_api_client.dart';
import '../api/http_core_api_client.dart';
import '../api/platform_transport_factory.dart';
import '../api/request_ids.dart';
import '../auth/supabase_auth.dart';
import '../auth/password_recovery.dart';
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
import '../../features/reader/report_cache_invalidator.dart';
import '../../features/reader/core_reader_preferences_repository.dart';
import '../../features/reader/reader_offline_store.dart';
import '../../features/reader/reader_preferences.dart';
import '../../features/report_pipeline/report_pipeline_api.dart';
import '../../features/settings/core_settings_repository.dart';
import '../../features/settings/core_settings_workflow_repository.dart';
import '../../features/today/core_today_repository.dart';
import '../../features/explore/core_explore_repository.dart';
import '../../features/format_studio/studio_repository.dart';

/// Menyusun ulang repositori stateful saat batas akun berubah.
class ProductionClientRuntime extends ChangeNotifier {
  /// Menyuntikkan transport dan cache nyata atau adapter terisolasi untuk uji.
  ProductionClientRuntime({
    required this.config,
    required this.auth,
    required CoreApiClient client,
    ReaderCacheStore? cacheStore,
  }) : _client = client,
       _cacheStore = cacheStore ?? FileReaderCacheStore() {
    onboardingRepository = CoreOnboardingRepository(
      auth: auth,
      client: AuthenticatedCoreApiClient(delegate: client, session: auth),
      metadataFactory: metadata,
    );
    recovery = PasswordRecoveryController(auth: auth);
    _bindAccount();
    auth.addListener(_accountChanged);
  }

  /// Memulihkan sesi aman sebelum memverifikasi profil yang disediakan operator.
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
    final runtime = ProductionClientRuntime(
      config: config,
      auth: auth,
      client: HttpCoreApiClient(
        transport: createPlatformCoreHttpTransport(baseUri: config.coreApiUri!),
      ),
    );
    runtime.sessionBootstrap = await runtime.onboardingRepository
        .restoreSession();
    return runtime;
  }

  late final PasswordRecoveryController recovery;
  final ClientRuntimeConfig config;
  final SupabaseAuthSessionManager auth;
  final CoreApiClient _client;
  late CoreApiClient _accountClient;
  final ReaderCacheStore _cacheStore;
  String? _accountId;
  ReaderAssetLoader? _assetLoader;
  LoginResult sessionBootstrap = const LoginResult.sessionExpired();
  late CoreReportPipelineApi reportPipelineApi;
  late CoreTodayRepository todayRepository;
  late CoreWorkflowRepository workflowRepository;
  late CorePendingRepository pendingRepository;
  late CoreLibraryRepository libraryRepository;
  late final CoreOnboardingRepository onboardingRepository;
  late CoreSettingsRepository settingsRepository;
  late CoreSettingsWorkflowRepository settingsWorkflowRepository;
  late CoreReaderRepository readerRepository;
  late NotificationRepository notificationRepository;
  late ReaderPreferencesRepository readerPreferencesRepository;
  late CoreExploreRepository exploreRepository;
  late StudioRepository studioRepository;

  bool get isSignedIn => auth.isSignedIn;

  /// Membuat metadata tanpa menyimpan token pada repositori fitur.
  ApiRequestMetadata metadata({String? idempotencyKey}) => ApiRequestMetadata(
    correlationId: newCorrelationId(),
    idempotencyKey: idempotencyKey,
  );

  /// Memutus cache akun lama sebelum memberitahukan shell untuk membuang layar.
  void _accountChanged() {
    final previous = _accountId;
    unawaited(recovery.cancel());
    _bindAccount();
    if (previous != null) unawaited(_cacheStore.clearAccount(previous));
    notifyListeners();
  }

  /// Membentuk satu scope akun dengan client yang menolak respons sesi lama.
  void _bindAccount() {
    _assetLoader?.close();
    _assetLoader = config.coreApiUri == null
        ? null
        : ReaderAssetLoader(
            baseUri: config.coreApiUri!,
            storageUri: config.supabaseUri,
            session: auth,
          );
    _accountId = auth.userId;
    sessionBootstrap = const LoginResult.sessionExpired();
    final generation = auth.accountGeneration;
    final client = AuthenticatedCoreApiClient(
      delegate: _client,
      session: auth,
      accountGeneration: generation,
    );
    _accountClient = client;
    final invalidator = ReportCacheInvalidator(
      store: _cacheStore,
      accountId: _accountId,
      isActive: () => generation == auth.accountGeneration,
    );
    reportPipelineApi = CoreReportPipelineApi(client: client);
    studioRepository = StudioRepository(
      client: client,
      metadataFactory: metadata,
    );
    todayRepository = CoreTodayRepository(
      client: client,
      metadataFactory: metadata,
    );
    workflowRepository = CoreWorkflowRepository(
      client: client,
      metadataFactory: metadata,
    );
    pendingRepository = CorePendingRepository(
      client: client,
      reportApi: reportPipelineApi,
      metadataFactory: metadata,
    );
    libraryRepository = CoreLibraryRepository(
      api: reportPipelineApi,
      metadataFactory: metadata,
      cacheInvalidator: invalidator,
    );
    settingsRepository = CoreSettingsRepository(
      client: client,
      metadataFactory: metadata,
    );
    settingsWorkflowRepository = CoreSettingsWorkflowRepository(
      client: client,
      metadataFactory: metadata,
    );
    readerRepository = CoreReaderRepository(
      api: reportPipelineApi,
      client: client,
      metadataFactory: metadata,
      assetBaseUri: config.coreApiUri,
      assetLoader: _assetLoader,
      cacheStore: _cacheStore,
      accountId: _accountId,
      cacheInvalidator: invalidator,
      isActive: () => generation == auth.accountGeneration,
    );
    notificationRepository = CoreNotificationRepository(
      client: client,
      metadataFactory: metadata,
    );
    readerPreferencesRepository = CoreReaderPreferencesRepository(
      client: client,
      metadataFactory: metadata,
    );
    exploreRepository = CoreExploreRepository(
      client: client,
      metadataFactory: metadata,
    );
  }

  /// Membuat sesi Explore khusus room tanpa mengubah holding area riset.
  CoreExploreRepository exampleExploreRepository(String roomId) {
    if (!isUuidValue(roomId)) {
      throw const FormatException('Invalid Studio room');
    }
    return CoreExploreRepository(
      client: _accountClient,
      metadataFactory: metadata,
      exampleRoomId: roomId,
    );
  }

  /// Membatasi pemuatan aset preview pada satu room dan generasi akun aktif.
  ReaderAssetLoader? studioAssetLoader(String roomId) {
    if (!isUuidValue(roomId)) {
      throw const FormatException('Invalid Studio room');
    }
    final baseUri = config.coreApiUri;
    if (baseUri == null) return null;
    return ReaderAssetLoader(
      baseUri: baseUri,
      session: auth,
      storageUri: config.supabaseUri,
      studioRoomId: roomId,
    );
  }

  /// Melepas listener runtime tanpa mengubah sesi milik pemanggil.
  @override
  void dispose() {
    auth.removeListener(_accountChanged);
    _assetLoader?.close();
    super.dispose();
  }

  /// Profil Core tetap menjadi syarat akses resource yang dibatasi server.
  SessionState get sessionState => SessionState(
    isActive: isSignedIn,
    isSetupComplete: isSignedIn && sessionBootstrap.isReady,
    allowServerScopedResources: isSignedIn && sessionBootstrap.isReady,
  );

  String? get loginGateMessage => !isSignedIn || sessionBootstrap.isReady
      ? null
      : sessionBootstrap.safeMessage;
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
