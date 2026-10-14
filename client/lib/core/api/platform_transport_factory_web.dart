// Purpose: membangun adapter jaringan BrowserClient untuk browser.
// Pemilihan ini tidak menyatakan seluruh antarmuka Flutter telah siap untuk web.

import 'core_http_transport.dart';
import 'package:http/browser_client.dart';
import 'platform_transport_web.dart';

/// Membuat transport BrowserClient untuk browser.
CoreHttpTransport createPlatformCoreHttpTransport({required Uri baseUri}) =>
    BrowserCoreHttpTransport(baseUri: baseUri, client: BrowserClient());
