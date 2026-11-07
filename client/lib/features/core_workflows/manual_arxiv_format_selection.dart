/// Pemilihan format dinamis untuk pengajuan manual tanpa mutasi pengaturan default.
part of 'core_workflow_screens.dart';

extension _ManualArxivFormatSelection on _ManualArxivScreenState {
  /// Menyimpan referensi eksplisit lalu memuat ulang status duplikat format terpilih.
  Future<void> _chooseDynamicFormat() async {
    final catalog = widget.formatRepository;
    if (catalog == null || _busy) return;
    final chosen = await showFormatCatalogDialog(
      context,
      load: catalog.catalog,
      current: _selectedFormat?.reference.identity,
      onCreate: widget.onCreateFormat,
      onSave: (option) async {
        _updateFormat(() => _selectedFormat = option);
      },
    );
    if (chosen == true && mounted && _preview != null) await _check();
  }

  /// Menampilkan nama format manusiawi dengan satu jalur pemilihan bersama.
  Widget _dynamicFormatPicker() => Card(
    child: ListTile(
      title: const Text('Report format'),
      subtitle: Text(_selectedFormat?.name ?? _defaultFormatName),
      trailing: const Icon(Icons.expand_more),
      onTap: _busy ? null : _chooseDynamicFormat,
    ),
  );
}
