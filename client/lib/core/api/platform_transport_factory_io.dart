// Purpose: membangun adapter jaringan untuk Android dan runtime Dart IO.
// Semua detail HttpClient dibatasi pada modul platform ini.

import 'core_http_transport.dart';
import 'platform_transport_io.dart';

/// Membuat transport berbasis IO untuk Android.
CoreHttpTransport createPlatformCoreHttpTransport({required Uri baseUri}) =>
    IoCoreHttpTransport(baseUri: baseUri);
