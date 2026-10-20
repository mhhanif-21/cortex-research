// Menyediakan layar UpdateRequired dari snapshot runtime gate nyata.
// Layar memakai state view core/ui dan menampilkan tautan toko bila tersedia.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_state_views.dart';

/// Layar kewajiban pembaruan aplikasi dengan aksi menuju toko aplikasi.
class UpdateRequiredScreen extends StatelessWidget {
  /// Membuat layar update required dari pesan, tautan toko, dan aksi pembaruan.
  const UpdateRequiredScreen({
    super.key,
    this.message,
    this.storeUrl,
    this.onUpdate,
  });

  static const _defaultMessage =
      'This version of Cortex Research is no longer supported. '
      'Update the app to keep reading your reports.';

  /// Pesan nyata dari snapshot runtime gate bila tersedia.
  final String? message;

  /// Tautan toko aplikasi nyata dari snapshot bila tersedia.
  final Uri? storeUrl;

  /// Aksi membuka toko aplikasi yang disediakan lead.
  final VoidCallback? onUpdate;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final store = storeUrl;
    return Scaffold(
      key: const ValueKey('system-update-required'),
      backgroundColor: tokens.background,
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: <Widget>[
                AppEmptyState(
                  icon: Icons.system_update_alt,
                  title: 'Update required',
                  message: message ?? _defaultMessage,
                  actionLabel: 'Update app',
                  onAction: onUpdate,
                ),
                if (store != null)
                  Padding(
                    padding: const EdgeInsets.fromLTRB(24, 0, 24, 24),
                    child: Text(
                      store.toString(),
                      textAlign: TextAlign.center,
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontSize: 12, color: tokens.inkSoft),
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
