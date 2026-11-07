/// Editor nama yang mempertahankan input saat gagal dan mengonfirmasi Back yang membuang perubahan.
library;

import 'package:flutter/material.dart';
import '../../core/ui/app_overlays.dart';

/// Menyimpan metadata melalui callback nyata tanpa menutup editor sebelum sukses.
Future<bool?> showStudioNameDialog(
  BuildContext context, {
  required String name,
  required Future<void> Function(String) onSave,
}) => showDialog<bool>(
  context: context,
  barrierDismissible: false,
  builder: (_) => _StudioNameDialog(name: name, onSave: onSave),
);

/// Memisahkan state form nama dari state room dan publikasi format.
class _StudioNameDialog extends StatefulWidget {
  const _StudioNameDialog({required this.name, required this.onSave});
  final String name;
  final Future<void> Function(String) onSave;

  @override
  State<_StudioNameDialog> createState() => _StudioNameDialogState();
}

class _StudioNameDialogState extends State<_StudioNameDialog> {
  late final TextEditingController _name;
  bool _saving = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _name = TextEditingController(text: widget.name);
  }

  @override
  void dispose() {
    _name.dispose();
    super.dispose();
  }

  /// Mengonfirmasi kehilangan perubahan hanya ketika pengguna menekan Back.
  Future<void> _back() async {
    if (_saving) return;
    final dirty = _name.text.trim() != widget.name;
    if (dirty) {
      final discard = await showAppConfirmDialog(
        context,
        title: 'Discard name changes?',
        message: 'The new name has not been saved.',
        confirmLabel: 'Discard',
        cancelLabel: 'Keep editing',
      );
      if (!mounted || !discard) return;
    }
    if (mounted) Navigator.of(context).pop(false);
  }

  /// Menjaga draft saat server menolak versi atau koneksi tidak tersedia.
  Future<void> _save() async {
    if (_saving || _name.text.trim().isEmpty) return;
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      await widget.onSave(_name.text.trim());
      if (mounted) Navigator.of(context).pop(true);
    } on Object {
      if (mounted) {
        setState(() {
          _saving = false;
          _error =
              'The name could not be saved. Your changes are kept; try again.';
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) => PopScope<bool>(
    canPop: false,
    onPopInvokedWithResult: (didPop, _) {
      if (!didPop) _back();
    },
    child: AlertDialog(
      title: const Text('Format name'),
      content: SizedBox(
        width: 420,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(
                controller: _name,
                autofocus: true,
                enabled: !_saving,
                maxLength: 100,
                decoration: const InputDecoration(labelText: 'Name'),
                onChanged: (_) => setState(() {}),
              ),
              if (_error != null) Text(_error!),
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
          onPressed:
              _saving ||
                  _name.text.trim().isEmpty ||
                  _name.text.trim() == widget.name
              ? null
              : _save,
          child: Text(_saving ? 'Saving…' : 'Save'),
        ),
      ],
    ),
  );
}
