// Purpose: menyediakan kegagalan eksplisit pada platform tanpa adapter jaringan.
// Factory ini tidak mengganti transport produksi dengan implementasi palsu.

import 'core_http_transport.dart';

/// Gagal secara eksplisit pada platform yang belum memiliki adapter.
CoreHttpTransport createPlatformCoreHttpTransport({required Uri baseUri}) =>
    throw UnsupportedError('No HTTP transport is available on this platform.');
