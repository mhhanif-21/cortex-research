// Purpose: memvalidasi konfigurasi build Flutter non-rahasia pada batas bootstrap produksi.
// Rahasia untuk Core, Worker, dan penyedia tidak pernah dibaca klien; kunci anon Supabase adalah pengenal klien publik.

class ClientRuntimeConfig {
  const ClientRuntimeConfig({
    required this.coreApiBaseUrl,
    required this.supabaseUrl,
    required this.supabaseAnonKey,
    required this.androidApplicationId,
    this.runtimeMode = 'production',
    this.repositoryBinding = 'core-http',
  });

  factory ClientRuntimeConfig.fromEnvironment() {
    return const ClientRuntimeConfig(
      coreApiBaseUrl: String.fromEnvironment('CORE_API_BASE_URL'),
      supabaseUrl: String.fromEnvironment('SUPABASE_URL'),
      supabaseAnonKey: String.fromEnvironment('SUPABASE_ANON_KEY'),
      androidApplicationId: String.fromEnvironment('ANDROID_APPLICATION_ID'),
      runtimeMode: String.fromEnvironment(
        'CLIENT_RUNTIME_MODE',
        defaultValue: 'production',
      ),
      repositoryBinding: String.fromEnvironment(
        'CLIENT_REPOSITORY_BINDING',
        defaultValue: 'core-http',
      ),
    );
  }

  final String coreApiBaseUrl;
  final String supabaseUrl;
  final String supabaseAnonKey;
  final String androidApplicationId;
  final String runtimeMode;
  final String repositoryBinding;

  bool get hasAuthConfiguration =>
      _isConfiguredUrl(supabaseUrl) && supabaseAnonKey.trim().isNotEmpty;

  bool get hasCoreConfiguration => _isConfiguredUrl(coreApiBaseUrl);

  bool get isProductionReady =>
      validationError == null && hasAuthConfiguration && hasCoreConfiguration;

  String? get validationError {
    final mode = runtimeMode.trim().toLowerCase();
    if (!const <String>{'local', 'test', 'production'}.contains(mode)) {
      return 'CLIENT_RUNTIME_MODE tidak valid.';
    }
    if (mode == 'production' &&
        _isForbiddenProductionBinding(repositoryBinding)) {
      return 'CLIENT_REPOSITORY_BINDING tidak boleh memakai mock/fake/in-memory di production.';
    }
    if (mode == 'production' && !_isValidApplicationId(androidApplicationId)) {
      return 'ANDROID_APPLICATION_ID belum dikonfigurasi dengan benar.';
    }
    if (!hasCoreConfiguration) {
      return 'CORE_API_BASE_URL belum dikonfigurasi.';
    }
    if (!hasAuthConfiguration) {
      return 'SUPABASE_URL dan SUPABASE_ANON_KEY belum dikonfigurasi.';
    }
    return null;
  }

  Uri? get coreApiUri => _parseUri(coreApiBaseUrl);
  Uri? get supabaseUri => _parseUri(supabaseUrl);

  static Uri? _parseUri(String value) {
    final uri = Uri.tryParse(value.trim());
    if (uri == null || uri.host.isEmpty) return null;
    return uri;
  }

  static bool _isConfiguredUrl(String value) {
    final uri = _parseUri(value);
    if (uri == null) return false;
    final scheme = uri.scheme.toLowerCase();
    final localDevelopmentHost =
        uri.host == 'localhost' ||
        uri.host == '127.0.0.1' ||
        uri.host == 'host.docker.internal';
    return scheme == 'https' || (scheme == 'http' && localDevelopmentHost);
  }

  static bool _isValidApplicationId(String value) {
    return RegExp(
      r'^[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+$',
    ).hasMatch(value.trim());
  }

  static bool _isForbiddenProductionBinding(String value) {
    final normalized = value.trim().toLowerCase();
    if (normalized.isEmpty) return true;
    return const <String>[
      'mock',
      'fake',
      'inmemory',
      'in_memory',
      'demo',
      'fixture',
      'placeholder',
    ].any(normalized.contains);
  }
}
