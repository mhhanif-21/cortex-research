/// Batas tautan sumber Android dengan validasi URI dan penanganan kegagalan nyata.
library;

import 'package:flutter/services.dart';
import 'reader_screen.dart';
import 'safe_markdown.dart';

/// Membuka sumber melalui intent Android tanpa mengirim bearer atau URL privat.
class AndroidReaderLinkOpener implements ExternalLinkOpener {
  /// Melaporkan ketidaktersediaan aplikasi pembuka melalui UI pemanggil.
  const AndroidReaderLinkOpener({required this.onUnavailable});
  final void Function() onUnavailable;
  static const _channel = MethodChannel(
    'com.cortexresearch.client/reader_links',
  );

  @override
  Future<void> open(String value) async {
    final uri = Uri.tryParse(value);
    if (!SafeUriPolicy.isAllowed(value) ||
        uri == null ||
        uri.userInfo.isNotEmpty) {
      onUnavailable();
      return;
    }
    try {
      await _channel.invokeMethod<void>('open', value);
    } on PlatformException {
      onUnavailable();
    } on MissingPluginException {
      onUnavailable();
    }
  }
}
