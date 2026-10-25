// Menerima tautan Android pada cold start dan intent baru tanpa mencatat token.

import 'package:flutter/services.dart';

/// Menjembatani intent Android dengan controller recovery tanpa plugin tambahan.
class AuthRecoveryLinkReceiver {
  /// Memakai channel aplikasi yang juga dapat diinjeksi pada pengujian.
  AuthRecoveryLinkReceiver({MethodChannel? channel})
    : _channel =
          channel ??
          const MethodChannel('com.cortexresearch.client/auth_links');
  final MethodChannel _channel;
  bool _disposed = false;

  /// Memasang handler warm start sebelum mengonsumsi intent cold start.
  Future<void> start(Future<void> Function(Uri uri) onLink) async {
    Future<void> deliver(Object? raw) async {
      if (_disposed || raw is! String) return;
      final uri = Uri.tryParse(raw);
      if (uri != null) await onLink(uri);
    }

    _channel.setMethodCallHandler((call) async {
      if (call.method == 'onLink') await deliver(call.arguments);
    });
    try {
      await deliver(await _channel.invokeMethod<String>('initialLink'));
    } on MissingPluginException {
      // Platform selain Android tidak menjanjikan callback recovery native.
    } on PlatformException {
      // Kegagalan platform tidak boleh mengekspos URL autentikasi melalui log.
    }
  }

  /// Menghentikan penerimaan saat shell aplikasi dibuang.
  void dispose() {
    _disposed = true;
    _channel.setMethodCallHandler(null);
  }
}
