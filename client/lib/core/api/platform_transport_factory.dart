// Purpose: memilih adapter jaringan sesuai platform saat runtime.
// Import kondisional mencegah dart:io masuk ke compilation unit browser.

import 'core_http_transport.dart';
import 'platform_transport_factory_stub.dart'
    if (dart.library.io) 'platform_transport_factory_io.dart'
    if (dart.library.html) 'platform_transport_factory_web.dart'
    as platform_factory;

/// Membuat transport yang sesuai dengan platform saat ini.
CoreHttpTransport createPlatformCoreHttpTransport({required Uri baseUri}) =>
    platform_factory.createPlatformCoreHttpTransport(baseUri: baseUri);
