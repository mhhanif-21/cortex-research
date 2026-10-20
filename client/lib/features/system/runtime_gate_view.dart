// Menyediakan widget gate runtime yang memutuskan tampilan dari snapshot port.
// Port default aman mengembalikan state normal sehingga gate tidak pernah palsu.

import 'package:flutter/material.dart';

import 'access_revoked_screen.dart';
import 'maintenance_screen.dart';
import 'runtime_gate_port.dart';
import 'update_required_screen.dart';

/// Menampilkan layar gate hanya saat snapshot port menyatakan gangguan nyata.
class RuntimeGateView extends StatefulWidget {
  /// Membuat gate dengan port pemuatan, konten normal, dan callback aksi lead.
  const RuntimeGateView({
    super.key,
    required this.port,
    required this.child,
    this.onSignOut,
    this.onUpdate,
  });

  /// Port yang memuat keadaan gate runtime terkini.
  final RuntimeGatePort port;

  /// Konten normal yang ditampilkan saat snapshot menyatakan state normal.
  final Widget child;

  /// Aksi keluar saat akses dicabut yang disediakan lead.
  final VoidCallback? onSignOut;

  /// Aksi membuka toko aplikasi saat pembaruan wajib.
  final VoidCallback? onUpdate;

  @override
  State<RuntimeGateView> createState() => _RuntimeGateViewState();
}

/// Memuat snapshot gate dan memilih antara konten normal atau layar gate.
class _RuntimeGateViewState extends State<RuntimeGateView> {
  RuntimeGateSnapshot? _snapshot;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void didUpdateWidget(RuntimeGateView oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.port != widget.port) {
      _snapshot = null;
      _load();
    }
  }

  /// Memuat snapshot gate terkini dari port nyata.
  Future<void> _load() async {
    final snapshot = await widget.port.load();
    if (!mounted) return;
    setState(() => _snapshot = snapshot);
  }

  @override
  Widget build(BuildContext context) {
    final snapshot = _snapshot;
    if (snapshot == null || snapshot.state == RuntimeGateState.normal) {
      return widget.child;
    }
    final message = snapshot.message.isEmpty ? null : snapshot.message;
    return switch (snapshot.state) {
      RuntimeGateState.maintenance => MaintenanceScreen(
        message: message,
        onRetry: _load,
      ),
      RuntimeGateState.updateRequired => UpdateRequiredScreen(
        message: message,
        storeUrl: snapshot.storeUrl,
        onUpdate: widget.onUpdate,
      ),
      RuntimeGateState.accessRevoked => AccessRevokedScreen(
        message: message,
        onSignOut: widget.onSignOut,
      ),
      RuntimeGateState.normal => widget.child,
    };
  }
}
