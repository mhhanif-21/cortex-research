// Purpose: memaksa compiler web menelusuri factory transport dan adapter browser.
// Entrypoint ini hanya membuat adapter tanpa mengirim permintaan jaringan.

import 'package:cortex_research_client/core/api/platform_transport_factory.dart';

/// Membuat transport tanpa mengirim permintaan sebagai pemeriksaan compile web.
void main() {
  createPlatformCoreHttpTransport(
    baseUri: Uri.parse('https://transport-check.invalid'),
  );
}
