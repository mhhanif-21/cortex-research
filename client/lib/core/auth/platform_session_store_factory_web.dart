// Purpose: menjaga sesi browser hanya selama umur proses aplikasi.
// Token tidak ditulis ke localStorage atau sessionStorage yang dapat dibaca JavaScript.

import 'browser_auth_session_store.dart';
import 'supabase_auth.dart';

/// Memakai sesi memori privat selama umur halaman browser.
AuthSessionStore createPlatformAuthSessionStore() => BrowserAuthSessionStore();
