// Purpose: memilih penyimpanan sesi berbasis fasilitas aman pada platform IO.
// Android tetap memakai keystore melalui plugin penyimpanan aman yang sudah ada.

import 'supabase_auth.dart';

/// Memakai plugin yang menyimpan token melalui keystore atau keychain.
AuthSessionStore createPlatformAuthSessionStore() =>
    FlutterSecureAuthSessionStore();
