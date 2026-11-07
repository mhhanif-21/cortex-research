/// Detail revisi format terbit dengan navigasi ke draft perubahan.
library;

import 'package:flutter/material.dart';
import '../../core/api/json_codec.dart';
import '../../core/ui/app_overlays.dart';
import '../report_formats/report_format_reference.dart';
import 'format_rules_view.dart';
import 'studio_repository.dart';

/// Membaca revisi nyata tanpa membuat riwayat versi yang tidak tersedia.
class FormatDetailScreen extends StatefulWidget {
  /// Mengikat detail pada revisi yang dipilih dari katalog server.
  const FormatDetailScreen({
    super.key,
    required this.repository,
    required this.format,
    required this.onEdit,
  });
  final StudioRepository repository;
  final ReportFormatOption format;
  final Future<void> Function(String roomId) onEdit;

  @override
  State<FormatDetailScreen> createState() => _FormatDetailScreenState();
}

class _FormatDetailScreenState extends State<FormatDetailScreen> {
  Map<String, Object?>? _specification;
  bool _loading = true;
  bool _failed = false;
  bool _archiving = false;
  String? _archiveError;

  @override
  void initState() {
    super.initState();
    _load();
  }

  /// Memuat ulang hanya revisi immutable yang diminta.
  Future<void> _load() async {
    setState(() {
      _loading = true;
      _failed = false;
    });
    final reference = widget.format.reference;
    final result = await widget.repository.revision(
      reference.identity.key,
      reference.revision,
    );
    if (!mounted) return;
    setState(() {
      _loading = false;
      _failed = !result.isSuccess;
      if (result.isSuccess) {
        _specification = requireJsonObject(result.value!['specification']);
      }
    });
  }

  /// Mengarsipkan setelah konfirmasi dan menampilkan guard default dari server.
  Future<void> _archive() async {
    final confirmed = await showAppConfirmDialog(
      context,
      title: 'Archive format?',
      message:
          'Existing reports stay available. This format will no longer appear when creating reports.',
      confirmLabel: 'Archive',
    );
    if (!mounted || !confirmed || _archiving) return;
    setState(() => _archiving = true);
    final result = await widget.repository.archive(
      widget.format.reference.identity.key,
    );
    if (!mounted) return;
    if (result.isSuccess) {
      Navigator.of(context).pop();
      return;
    }
    setState(() {
      _archiving = false;
      _archiveError = result.error?.statusCode == 409
          ? 'Choose another default format in Settings before archiving this one.'
          : 'The format could not be archived. Please try again.';
    });
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: Text(widget.format.name),
      actions: [
        IconButton(
          tooltip: 'Archive format',
          onPressed: _archiving ? null : _archive,
          icon: const Icon(Icons.archive_outlined),
        ),
      ],
    ),
    body: SafeArea(
      child: _loading
          ? const Center(child: CircularProgressIndicator())
          : _failed
          ? Center(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Text('The format could not be loaded.'),
                  TextButton(onPressed: _load, child: const Text('Try again')),
                ],
              ),
            )
          : Column(
              children: [
                if (_archiveError != null)
                  Padding(
                    padding: const EdgeInsets.all(16),
                    child: Text(_archiveError!),
                  ),
                Expanded(
                  child: SingleChildScrollView(
                    padding: const EdgeInsets.all(16),
                    child: FormatRulesView(specification: _specification!),
                  ),
                ),
                Padding(
                  padding: const EdgeInsets.all(16),
                  child: SizedBox(
                    width: double.infinity,
                    child: FilledButton(
                      onPressed: () async {
                        await widget.onEdit(
                          widget.format.reference.identity.key,
                        );
                        if (context.mounted) Navigator.of(context).pop();
                      },
                      child: const Text('Edit format'),
                    ),
                  ),
                ),
              ],
            ),
    ),
  );
}
