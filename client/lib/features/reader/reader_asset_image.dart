// Menampilkan gambar privat dari byte tanpa bearer pada ImageProvider Flutter.

import 'dart:typed_data';

import 'package:flutter/widgets.dart';

import '../../core/api/reader_asset_loader.dart';

/// Mempertahankan teks report saat pemuatan satu gambar gagal.
class ReaderAssetImage extends StatefulWidget {
  /// Memakai loader sesi aktif atau jalur publik tanpa header privat.
  const ReaderAssetImage({
    super.key,
    required this.uri,
    this.loader,
    required this.errorBuilder,
    this.loadingBuilder,
  });
  final Uri uri;
  final ReaderAssetLoader? loader;
  final ImageErrorWidgetBuilder errorBuilder;
  final ImageLoadingBuilder? loadingBuilder;

  /// Membentuk pemuatan gambar sekali untuk masa hidup widget.
  @override
  State<ReaderAssetImage> createState() => _ReaderAssetImageState();
}

/// Mengabaikan respons gambar setelah scope widget tidak lagi terpasang.
class _ReaderAssetImageState extends State<ReaderAssetImage> {
  Future<Uint8List>? _bytes;

  /// Menyiapkan permintaan memakai identitas loader yang diberikan.
  @override
  void initState() {
    super.initState();
    _bytes = widget.loader?.load(widget.uri);
  }

  /// Mengulang hanya jika aset atau scope akun benar-benar berubah.
  @override
  void didUpdateWidget(ReaderAssetImage oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.uri != widget.uri || oldWidget.loader != widget.loader) {
      _bytes = widget.loader?.load(widget.uri);
    }
  }

  /// Menggunakan byte terautentikasi tanpa menyimpan kredensial pada cache gambar.
  @override
  Widget build(BuildContext context) {
    if (_bytes == null) {
      return Image.network(
        widget.uri.toString(),
        fit: BoxFit.contain,
        errorBuilder: widget.errorBuilder,
        loadingBuilder: widget.loadingBuilder,
      );
    }
    return FutureBuilder<Uint8List>(
      future: _bytes,
      builder: (context, snapshot) {
        if (snapshot.hasError) {
          return widget.errorBuilder(context, snapshot.error!, null);
        }
        if (!snapshot.hasData) {
          return const SizedBox(
            height: 48,
            child: Center(child: Text('Loading image…')),
          );
        }
        return Image.memory(
          snapshot.data!,
          fit: BoxFit.contain,
          errorBuilder: widget.errorBuilder,
          frameBuilder: (context, child, frame, synchronous) =>
              synchronous || frame != null
              ? child
              : const SizedBox(
                  height: 48,
                  child: Center(child: Text('Loading image…')),
                ),
        );
      },
    );
  }
}
