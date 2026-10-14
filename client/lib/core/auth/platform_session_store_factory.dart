// Purpose: memilih penyimpanan sesi yang sesuai dengan kemampuan platform.
// Browser memakai memori per proses; Android memakai penyimpanan aman sistem operasi.

import 'supabase_auth.dart';
import 'platform_session_store_factory_stub.dart'
    if (dart.library.io) 'platform_session_store_factory_io.dart'
    if (dart.library.html) 'platform_session_store_factory_web.dart'
    as platform_factory;

/// Membuat penyimpanan sesi sesuai dengan batas keamanan platform.
AuthSessionStore createPlatformAuthSessionStore() =>
    platform_factory.createPlatformAuthSessionStore();
