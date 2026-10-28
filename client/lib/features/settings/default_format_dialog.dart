// Menyimpan satu pilihan format tanpa mengubah draft pengaturan lain.
import 'package:flutter/material.dart';
import '../report_pipeline/report_pipeline_models.dart';
import 'settings_workflow_models.dart';

/// Menampilkan pilihan kanonik dan mempertahankan draft saat request gagal.
Future<bool?> showDefaultFormatDialog(
  BuildContext context, {
  required String current,
  required Future<void> Function(String value) onSave,
}) => showDialog<bool>(
  context: context,
  barrierDismissible: false,
  builder: (_) => _DefaultFormatDialog(current: current, onSave: onSave),
);

/// Mengisolasi state pending, error dan pilihan format selama dialog hidup.
class _DefaultFormatDialog extends StatefulWidget {
  /// Mengikat format tersimpan dan operasi server khusus format.
  const _DefaultFormatDialog({required this.current, required this.onSave});
  final String current;
  final Future<void> Function(String value) onSave;

  /// Membentuk state pemilih tanpa request pada saat memilih opsi.
  @override
  State<_DefaultFormatDialog> createState() => _DefaultFormatDialogState();
}

/// Menjalankan satu penyimpanan dan menutup dialog hanya setelah sukses.
class _DefaultFormatDialogState extends State<_DefaultFormatDialog> {
  late String _selected;
  bool _saving = false;
  String? _error;

  /// Memulai draft dari format yang benar-benar tersimpan.
  @override
  void initState() {
    super.initState();
    _selected = widget.current;
  }

  /// Mempertahankan pilihan dan menampilkan error bila penyimpanan ditolak.
  Future<void> _save() async {
    if (_saving) return;
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      await widget.onSave(_selected);
      if (mounted) Navigator.of(context).pop(true);
    } on Object catch (error) {
      if (mounted) {
        setState(() {
          _saving = false;
          _error = error is SettingsWorkflowFailure
              ? error.message
              : 'Default format could not be saved.';
        });
      }
    }
  }

  /// Menyusun daftar pilihan yang dapat digulir dengan aksi Save/Cancel.
  @override
  Widget build(BuildContext context) => PopScope<bool>(
    canPop: !_saving,
    child: AlertDialog(
      title: const Text('Default report format'),
      content: SizedBox(
        width: 420,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              for (final version in supportedPipelineVersions)
                ListTile(
                  key: ValueKey('default-format-$version'),
                  title: Text(reportFormatLabels[version]!),
                  selected: version == _selected,
                  leading: Icon(
                    version == _selected
                        ? Icons.radio_button_checked
                        : Icons.radio_button_off,
                  ),
                  onTap: _saving
                      ? null
                      : () => setState(() => _selected = version),
                ),
              if (_error != null)
                Text(_error!, key: const ValueKey('default-format-error')),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: _saving ? null : () => Navigator.of(context).pop(false),
          child: const Text('Cancel'),
        ),
        FilledButton(
          key: const ValueKey('default-format-save'),
          onPressed: _saving || _selected == widget.current ? null : _save,
          child: Text(_saving ? 'Saving…' : 'Save'),
        ),
      ],
    ),
  );
}
