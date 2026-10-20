// Menampilkan bagian Reports: format default, format pribadi, dan usage.
// Nilai format default berasal dari konfigurasi server yang nyata.

import 'package:flutter/material.dart';

import 'settings_widgets.dart';

/// Menampilkan entri laporan dengan nilai format default dari server.
class SettingsReportsSection extends StatelessWidget {
  /// Membuat bagian reports dengan label format dan aksi navigasi.
  const SettingsReportsSection({
    super.key,
    required this.defaultFormatLabel,
    this.onDefaultFormat,
    this.onMyFormats,
    this.onUsage,
  });

  final String defaultFormatLabel;
  final VoidCallback? onDefaultFormat;
  final VoidCallback? onMyFormats;
  final VoidCallback? onUsage;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        const SettingsSectionLabel(label: 'Reports'),
        SettingsRow(
          key: const ValueKey('settings-default-format'),
          title: 'Default format',
          value: defaultFormatLabel,
          onTap: onDefaultFormat,
        ),
        SettingsRow(
          key: const ValueKey('settings-my-formats'),
          title: 'My formats',
          value: 'Not available yet',
          onTap: onMyFormats,
        ),
        SettingsRow(
          key: const ValueKey('settings-usage-entry'),
          title: 'Usage and limits',
          value: 'View',
          onTap: onUsage,
        ),
      ],
    );
  }
}
