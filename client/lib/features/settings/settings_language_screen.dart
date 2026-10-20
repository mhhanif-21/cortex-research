// Menyediakan layar Language mandiri agar rute Settings dapat menyambungnya.
// Layar memakai LanguagePreferencePort dan tidak menyimpan pilihan secara palsu.

import 'package:flutter/material.dart';

import 'settings_language_view.dart';
import 'settings_ports.dart';
import 'settings_widgets.dart';

/// Layar pemilih bahasa aplikasi dan terjemahan abstrak.
class SettingsLanguageScreen extends StatelessWidget {
  /// Membuat layar bahasa dengan port preferensi dan aksi selesai.
  const SettingsLanguageScreen({super.key, required this.port, this.onDone});

  final LanguagePreferencePort port;
  final VoidCallback? onDone;

  @override
  Widget build(BuildContext context) {
    return SettingsSubScaffold(
      title: 'Language',
      subtitle: 'Applies to the app and to translated abstracts.',
      child: SettingsLanguageView(port: port, onDone: onDone),
    );
  }
}
