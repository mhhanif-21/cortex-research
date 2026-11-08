/// Layar penuh Format Space untuk memeriksa detail dan aturan draf format.
library;

import 'package:flutter/material.dart';
import 'format_rules_view.dart';

/// Menampilkan rincian aturan draf format pada layar penuh terdedikasi.
class FormatSpaceScreen extends StatelessWidget {
  /// Mengikat snapshot spesifikasi format yang akan diperiksa.
  const FormatSpaceScreen({
    super.key,
    required this.specification,
    this.specVersion,
  });

  final Map<String, Object?> specification;
  final int? specVersion;

  @override
  Widget build(BuildContext context) {
    final title = specification['name'] as String? ?? 'Format Rules';
    final versionLabel = specVersion != null ? ' (v$specVersion)' : '';
    return Scaffold(
      appBar: AppBar(title: Text('$title$versionLabel')),
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(16),
          child: FormatRulesView(specification: specification),
        ),
      ),
    );
  }
}
