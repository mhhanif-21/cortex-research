// Menyediakan port runtime gate untuk maintenance, update wajib, dan akses dicabut.
// Adapter bawaan menyatakan keadaan normal tanpa menampilkan gate palsu.

/// Menetapkan keadaan gate runtime yang dapat menghentikan alur aplikasi.
enum RuntimeGateState { normal, maintenance, updateRequired, accessRevoked }

/// Menyimpan hasil pemuatan gate runtime beserta pesan statusnya.
class RuntimeGateSnapshot {
  /// Membuat snapshot gate dengan state dan pesan yang jelas.
  const RuntimeGateSnapshot({
    required this.state,
    this.message = '',
    this.storeUrl,
  });

  final RuntimeGateState state;
  final String message;
  final Uri? storeUrl;
}

/// Antarmuka pemeriksaan gate runtime aplikasi.
abstract interface class RuntimeGatePort {
  /// Memuat keadaan gate runtime terkini.
  Future<RuntimeGateSnapshot> load();
}

/// Adapter yang menyatakan gate runtime belum tersedia sehingga state normal.
class UnavailableRuntimeGatePort implements RuntimeGatePort {
  /// Membuat adapter dengan default aman tanpa gate.
  const UnavailableRuntimeGatePort();

  /// Mengembalikan state normal tanpa pesan yang menyesatkan.
  @override
  Future<RuntimeGateSnapshot> load() async =>
      const RuntimeGateSnapshot(state: RuntimeGateState.normal);
}
