// Menampilkan format laporan bawaan yang aktif dari konfigurasi server.
// Nilai format default berasal dari konfigurasi server yang nyata.

import 'package:flutter/material.dart';

import 'settings_widgets.dart';

/// Menampilkan entri laporan dengan nilai format default dari server.
class SettingsReportsSection extends StatelessWidget {
  /// Membuat bagian reports dengan format bawaan yang aktif.
  const SettingsReportsSection({
    super.key,
    required this.defaultFormatLabel,
    required this.onChooseFormat,
    this.onMyFormats,
  });

  final String defaultFormatLabel;
  final VoidCallback? onChooseFormat;
  final VoidCallback? onMyFormats;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        const SettingsSectionLabel(label: 'Reports'),
        SettingsSurface(
          child: Column(
            children: [
              if (onMyFormats != null)
                SettingsRow(
                  title: 'My formats',
                  icon: Icons.dashboard_customize_outlined,
                  value: 'Create and manage',
                  onTap: onMyFormats,
                ),
              SettingsRow(
                key: const ValueKey('settings-default-format'),
                title: 'Default format',
                icon: Icons.description_outlined,
                value: defaultFormatLabel,
                onTap: onChooseFormat,
              ),
            ],
          ),
        ),
      ],
    );
  }
}
