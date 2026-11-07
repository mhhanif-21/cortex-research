/// Pemilih katalog bersama dengan pilihan lokal, Save/Cancel dan pemulihan galat.
library;

import 'package:flutter/material.dart';
import '../../core/api/api_models.dart';
import '../../core/ui/app_overlays.dart';
import 'report_format_reference.dart';

/// Membuka pilihan katalog untuk default atau pengajuan tanpa mengubah pilihan saat mengetuk.
Future<bool?> showFormatCatalogDialog(
  BuildContext context, {
  required Future<ApiResult<List<ReportFormatOption>>> Function() load,
  required Future<void> Function(ReportFormatOption) onSave,
  String title = 'Report format',
  String confirmLabel = 'Use format',
  FormatIdentity? current,
  Set<FormatIdentity> excluded = const {},
  Future<void> Function()? onCreate,
}) {
  FocusManager.instance.primaryFocus?.unfocus();
  return showAppSheet<bool>(
    context,
    title: title,
    builder: (_) => _FormatCatalogDialog(
      load: load,
      onSave: onSave,
      confirmLabel: confirmLabel,
      current: current,
      excluded: excluded,
      onCreate: onCreate,
    ),
  );
}

/// Menjaga draft pilihan serta error pada overlay yang sama sampai simpan berhasil.
class _FormatCatalogDialog extends StatefulWidget {
  const _FormatCatalogDialog({
    required this.load,
    required this.onSave,
    required this.confirmLabel,
    required this.current,
    required this.excluded,
    this.onCreate,
  });
  final Future<ApiResult<List<ReportFormatOption>>> Function() load;
  final Future<void> Function(ReportFormatOption) onSave;
  final String confirmLabel;
  final FormatIdentity? current;
  final Set<FormatIdentity> excluded;
  final Future<void> Function()? onCreate;

  @override
  State<_FormatCatalogDialog> createState() => _FormatCatalogDialogState();
}

class _FormatCatalogDialogState extends State<_FormatCatalogDialog> {
  List<ReportFormatOption> _options = [];
  FormatIdentity? _selected;
  bool _loading = true;
  bool _saving = false;
  bool _failed = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _selected = widget.current;
    _load();
  }

  /// Menyegarkan katalog tanpa mengembalikan pilihan pengguna ke opsi pertama.
  Future<void> _load() async {
    setState(() {
      _loading = true;
      _failed = false;
    });
    final result = await widget.load();
    if (!mounted) return;
    setState(() {
      _loading = false;
      _failed = !result.isSuccess;
      if (result.isSuccess) {
        _options = result.value!
            .where((item) => !widget.excluded.contains(item.reference.identity))
            .toList();
      }
    });
  }

  /// Menutup overlay hanya sesudah tindakan pemanggil benar-benar berhasil.
  Future<void> _save(ReportFormatOption option) async {
    if (_saving) return;
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      await widget.onSave(option);
      if (mounted) Navigator.of(context).pop(true);
    } on Object {
      if (mounted) {
        setState(() {
          _saving = false;
          _error = 'The selection could not be saved. Please try again.';
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    ReportFormatOption? chosen;
    for (final option in _options) {
      if (option.reference.identity == _selected) chosen = option;
    }
    return PopScope(
      canPop: !_saving,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          SizedBox(
            height:
                (MediaQuery.sizeOf(context).height -
                        MediaQuery.viewInsetsOf(context).bottom -
                        220)
                    .clamp(100, 420),
            child: _loading
                ? const Center(child: CircularProgressIndicator())
                : _failed
                ? Center(
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        const Text('Formats could not be loaded.'),
                        TextButton(
                          onPressed: _load,
                          child: const Text('Try again'),
                        ),
                      ],
                    ),
                  )
                : _options.isEmpty
                ? const Center(child: Text('No other formats are available.'))
                : ListView.builder(
                    itemCount: _options.length,
                    itemBuilder: (context, index) {
                      final option = _options[index];
                      final selected = option.reference.identity == _selected;
                      return ListTile(
                        title: Text(option.name),
                        subtitle: Text(
                          option.reference.identity.isCustom
                              ? 'Custom format'
                              : 'Built-in format',
                        ),
                        selected: selected,
                        leading: Icon(
                          selected
                              ? Icons.radio_button_checked
                              : Icons.radio_button_off,
                        ),
                        onTap: _saving
                            ? null
                            : () => setState(
                                () => _selected = option.reference.identity,
                              ),
                      );
                    },
                  ),
          ),
          if (widget.onCreate != null)
            TextButton.icon(
              onPressed: _saving
                  ? null
                  : () async {
                      await widget.onCreate!();
                      if (mounted) await _load();
                    },
              icon: const Icon(Icons.add),
              label: const Text('Create a format'),
            ),
          if (_error != null)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Text(_error!),
            ),
          const SizedBox(height: 8),
          Row(
            children: [
              Expanded(
                child: OutlinedButton(
                  onPressed: _saving
                      ? null
                      : () => Navigator.pop(context, false),
                  child: const Text('Cancel'),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: FilledButton(
                  onPressed: _saving || chosen == null
                      ? null
                      : () => _save(chosen!),
                  child: Text(_saving ? 'Saving…' : widget.confirmLabel),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}
