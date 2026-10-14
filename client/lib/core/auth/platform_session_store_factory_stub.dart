// Purpose: menyediakan kegagalan eksplisit bila target belum memiliki sesi.
// Implementasi fallback tidak menyimpan atau membuat kredensial.

import 'supabase_auth.dart';

/// Gagal secara eksplisit jika platform belum menyediakan penyimpanan sesi.
AuthSessionStore createPlatformAuthSessionStore() => throw UnsupportedError(
  'No auth session store is available on this platform.',
);
