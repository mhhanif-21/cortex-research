// Purpose: connect onboarding to Supabase Auth and Core settings in the
// production bootstrap.
// Boundary: notification permission is intentionally non-blocking here; the
// native push permission adapter is a later notification-release concern.

import '../../core/api/core_api_client.dart';
import '../../core/auth/supabase_auth.dart';
import '../settings/core_settings_repository.dart';
import '../settings/settings_models.dart';
import 'onboarding_controller.dart';

class CoreOnboardingRepository implements OnboardingRepository {
  CoreOnboardingRepository({
    required SupabaseAuthSessionManager auth,
    required CoreApiClient client,
    required SettingsRequestMetadataFactory metadataFactory,
  }) : _auth = auth,
       _settings = CoreSettingsRepository(
         client: client,
         metadataFactory: metadataFactory,
       );

  final SupabaseAuthSessionManager _auth;
  final CoreSettingsRepository _settings;

  @override
  Future<bool> signIn({required String email, required String password}) {
    return _auth.signIn(email: email, password: password);
  }

  @override
  Future<SettingsSnapshot> saveSettings(SettingsSnapshot settings) {
    return _settings.save(settings);
  }

  @override
  Future<NotificationPermissionState> requestNotificationPermission({
    required bool allow,
  }) async {
    // The user choice is retained by the onboarding state without blocking
    // authentication. Push-provider registration is outside T03's scope.
    return allow
        ? NotificationPermissionState.granted
        : NotificationPermissionState.denied;
  }
}
