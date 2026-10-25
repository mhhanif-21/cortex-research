// Menampilkan format laporan bawaan yang aktif dari konfigurasi server.
// Nilai format default berasal dari konfigurasi server yang nyata.

import 'package:flutter/material.dart';

import 'settings_widgets.dart';

/// Menampilkan entri laporan dengan nilai format default dari server.
class SettingsReportsSection extends StatelessWidget {
  /// Membuat bagian reports dengan format bawaan yang aktif.
  const SettingsReportsSection({super.key, required this.defaultFormatLabel});

  final String defaultFormatLabel;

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
        ),
      ],
    );
  }
}
