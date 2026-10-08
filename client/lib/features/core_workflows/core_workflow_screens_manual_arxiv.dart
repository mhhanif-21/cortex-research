// Part of core_workflow_screens: layar pengajuan paper arXiv manual.

part of 'core_workflow_screens.dart';

class ManualArxivScreen extends StatefulWidget {
  const ManualArxivScreen({super.key, required this.repository});

  final CoreWorkflowRepository repository;

  @override
  State<ManualArxivScreen> createState() => _ManualArxivScreenState();
}

class _ManualArxivScreenState extends State<ManualArxivScreen> {
  final TextEditingController _input = TextEditingController();
  bool _busy = false;
  bool _needsConfirmation = false;
  String _message = '';
  String _pipelineVersion = htmlSinglePaperV2;

  @override
  void dispose() {
    _input.dispose();
    super.dispose();
  }

  Future<void> _checkAndSubmit() async {
    final text = _input.text.trim();
    if (text.isEmpty) {
      setState(() => _message = 'Masukkan ID atau tautan arXiv terlebih dahulu.');
      return;
    }
    setState(() {
      _busy = true;
      _message = 'Memeriksa ketersediaan paper & sumber dokumen...';
    });

    final previewResult = await widget.repository.previewManualArxiv(
      input: text,
      pipelineVersion: _pipelineVersion,
    );
    if (!mounted) return;

    if (!previewResult.isReady || previewResult.value == null) {
      setState(() {
        _busy = false;
        _message = previewResult.message.isNotEmpty
            ? previewResult.message
            : 'Gagal memeriksa paper di arXiv.';
      });
      _showErrorDialog(
        title: 'Pemeriksaan Paper Gagal',
        message: previewResult.message.isNotEmpty
            ? previewResult.message
            : 'Paper tidak ditemukan atau metadata tidak dapat diakses saat ini.',
      );
      return;
    }

    final preview = previewResult.value!;
    setState(() {
      _busy = false;
      _message = '';
    });

    // 1. Validasi Duplikasi: Laporan sudah siap
    if (preview.existingStatus == 'ready' && preview.reportId != null) {
      _showDuplicateReadyDialog(preview);
      return;
    }

    // 2. Validasi Duplikasi: Sedang dalam proses pengerjaan
    if (preview.existingStatus == 'processing' && preview.paperId != null) {
      _showDuplicateProcessingDialog(preview);
      return;
    }

    // 3. Validasi Duplikasi: Sudah ada di antrean tertunda
    if (preview.existingStatus == 'deferred') {
      _showDuplicateDeferredDialog(preview);
      return;
    }

    // 4. Validasi Format Dokumen: Tidak memiliki sumber HTML
    if (!preview.hasHtmlSource) {
      _showHtmlUnavailableDialog(preview);
      return;
    }

    // 5. Validasi Khusus: Paper ditarik (Withdrawn)
    if (preview.withdrawn) {
      _showWithdrawnWarningDialog(preview);
      return;
    }

    // 6. Paper Baru & Valid: Tampilkan Modal Konfirmasi Bottom Sheet
    _showConfirmationBottomSheet(preview);
  }

  void _showErrorDialog({required String title, required String message}) {
    showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(title),
        content: Text(message),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(),
            child: const Text('Tutup'),
          ),
        ],
      ),
    );
  }

  void _showDuplicateReadyDialog(ManualArxivPreview preview) {
    showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Laporan Sudah Tersedia'),
        content: Text(
          'Laporan riset untuk paper "${preview.title}" sudah selesai dibuat sebelumnya. Anda dapat langsung membukanya tanpa perlu membuat ulang.',
        ),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(),
            child: const Text('Tutup'),
          ),
          FilledButton(
            onPressed: () {
              Navigator.of(ctx).pop();
              Navigator.of(context).pushReplacementNamed(
                AppRoutes.report(preview.reportId!),
              );
            },
            child: const Text('Buka Laporan Riset'),
          ),
        ],
      ),
    );
  }

  void _showDuplicateProcessingDialog(ManualArxivPreview preview) {
    showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Paper Sedang Diproses'),
        content: Text(
          'Paper "${preview.title}" saat ini sedang berada dalam proses pengerjaan oleh sistem komputasi.',
        ),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(),
            child: const Text('Tutup'),
          ),
          FilledButton(
            onPressed: () {
              Navigator.of(ctx).pop();
              Navigator.of(context).pushReplacementNamed(
                AppRoutes.reportGenerate(preview.paperId!),
                arguments: preview.jobId,
              );
            },
            child: const Text('Pantau Status'),
          ),
        ],
      ),
    );
  }

  void _showDuplicateDeferredDialog(ManualArxivPreview preview) {
    showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Paper Ada di Antrean Tertunda'),
        content: Text(
          'Paper "${preview.title}" telah tersimpan dalam daftar tertunda Anda. Anda dapat memulai pembuatan laporannya dari halaman antrean.',
        ),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(),
            child: const Text('Tutup'),
          ),
          FilledButton(
            onPressed: () {
              Navigator.of(ctx).pop();
              Navigator.of(context).pushReplacementNamed(AppRoutes.pending);
            },
            child: const Text('Buka Halaman Antrean'),
          ),
        ],
      ),
    );
  }

  void _showHtmlUnavailableDialog(ManualArxivPreview preview) {
    showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Format Dokumen Tidak Didukung'),
        content: Text(
          'Paper "${preview.title}" tidak memiliki format teks HTML lengkap (arXiv HTML maupun ar5iv).\n\nSistem saat ini hanya memproses paper berformat HTML untuk menjamin akurasi ekstraksi visual, tabel riset, dan formula LaTeX.',
        ),
        actions: <Widget>[
          FilledButton(
            onPressed: () => Navigator.of(ctx).pop(),
            child: const Text('Mengerti'),
          ),
        ],
      ),
    );
  }

  void _showWithdrawnWarningDialog(ManualArxivPreview preview) {
    showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Paper Telah Ditarik (Withdrawn)'),
        content: Text(
          'Paper "${preview.title}" telah ditandai ditarik oleh penulis di arXiv.\n\nApakah Anda ingin tetap melanjutkan proses pembuatan laporan riset?',
        ),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(),
            child: const Text('Batal'),
          ),
          FilledButton(
            onPressed: () {
              Navigator.of(ctx).pop();
              _submit(confirmed: true);
            },
            child: const Text('Tetap Lanjutkan'),
          ),
        ],
      ),
    );
  }

  void _showConfirmationBottomSheet(ManualArxivPreview preview) {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
      builder: (ctx) => SafeArea(
        child: Padding(
          padding: EdgeInsets.only(
            left: 20,
            right: 20,
            top: 20,
            bottom: MediaQuery.of(ctx).viewInsets.bottom + 20,
          ),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  const Text(
                    'Konfirmasi Paper',
                    style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold),
                  ),
                  IconButton(
                    icon: const Icon(Icons.close),
                    onPressed: () => Navigator.of(ctx).pop(),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              Card(
                elevation: 0,
                color: Theme.of(context).colorScheme.surfaceContainerHighest.withValues(alpha: 0.5),
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        preview.title,
                        style: const TextStyle(fontSize: 16, fontWeight: FontWeight.bold),
                      ),
                      const SizedBox(height: 8),
                      Text(
                        'Penulis: ${preview.authors.isNotEmpty ? preview.authors.join(", ") : "Tidak diketahui"}',
                        style: TextStyle(color: Colors.grey.shade700, fontSize: 13),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        'Publikasi: ${preview.publishedAt.year}-${preview.publishedAt.month.toString().padLeft(2, "0")}-${preview.publishedAt.day.toString().padLeft(2, "0")}',
                        style: TextStyle(color: Colors.grey.shade600, fontSize: 12),
                      ),
                      const SizedBox(height: 10),
                      Container(
                        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                        decoration: BoxDecoration(
                          color: Colors.green.shade50,
                          borderRadius: BorderRadius.circular(8),
                          border: Border.all(color: Colors.green.shade300),
                        ),
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Icon(Icons.check_circle, size: 14, color: Colors.green.shade700),
                            const SizedBox(width: 6),
                            Text(
                              'Format Dokumen HTML Lengkap Tersedia',
                              style: TextStyle(
                                fontSize: 12,
                                fontWeight: FontWeight.w600,
                                color: Colors.green.shade800,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 20),
              Row(
                children: [
                  Expanded(
                    child: OutlinedButton(
                      onPressed: () => Navigator.of(ctx).pop(),
                      child: const Text('Batal'),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: FilledButton(
                      key: const ValueKey('manual-arxiv-confirm-start'),
                      onPressed: () {
                        Navigator.of(ctx).pop();
                        _submit(confirmed: false);
                      },
                      child: const Text('Mulai Buat Laporan'),
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }

  Future<void> _submit({required bool confirmed}) async {
    setState(() {
      _busy = true;
      _message = 'Mengirim permohonan ke sistem...';
    });
    final result = await widget.repository.submitManualArxiv(
      input: _input.text,
      withdrawnConfirmation: confirmed,
      pipelineVersion: _pipelineVersion,
    );
    if (!mounted) return;
    if (result.state == CoreWorkflowState.conflict && !confirmed) {
      setState(() {
        _busy = false;
        _needsConfirmation = true;
        _message = 'Paper telah ditarik oleh penulis; konfirmasi diperlukan untuk melanjutkan.';
      });
      return;
    }
    setState(() {
      _busy = false;
      _message = _messageFor(result);
    });
    final outcome = result.value;
    if (!result.isReady || outcome == null) return;
    if (outcome.outcome == 'redirect' && outcome.reportId != null) {
      Navigator.of(context).pushReplacementNamed(AppRoutes.report(outcome.reportId!));
    } else if (outcome.outcome == 'queued' && outcome.paperId != null) {
      Navigator.of(context).pushReplacementNamed(
        AppRoutes.reportGenerate(outcome.paperId!),
        arguments: outcome.jobId,
      );
    } else if (outcome.outcome == 'deferred') {
      Navigator.of(context).pushReplacementNamed(AppRoutes.pending);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Tambah Paper ArXiv')),
    body: ListView(
      padding: const EdgeInsets.all(16),
      children: <Widget>[
        TextField(
          key: const ValueKey('manual-arxiv-input'),
          controller: _input,
          enabled: !_busy,
          decoration: const InputDecoration(
            labelText: 'ID atau URL ArXiv',
            hintText: '2401.12345 atau https://arxiv.org/abs/2401.12345',
            border: OutlineInputBorder(),
          ),
        ),
        const SizedBox(height: 12),
        DropdownButtonFormField<String>(
          key: const ValueKey('manual-arxiv-format'),
          isExpanded: true,
          value: _pipelineVersion,
          decoration: const InputDecoration(
            labelText: 'Format laporan',
            border: OutlineInputBorder(),
          ),
          items: supportedPipelineVersions
              .map(
                (version) => DropdownMenuItem<String>(
                  value: version,
                  child: Text(reportFormatLabels[version] ?? version),
                ),
              )
              .toList(growable: false),
          onChanged: _busy
              ? null
              : (value) {
                  if (value != null) setState(() => _pipelineVersion = value);
                },
        ),
        const SizedBox(height: 12),
        if (_busy) ...[
          const LinearProgressIndicator(),
          const SizedBox(height: 8),
        ],
        if (_message.isNotEmpty)
          Semantics(
            liveRegion: true,
            child: Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: Text(
                _message,
                style: TextStyle(
                  color: _busy ? Colors.blue.shade700 : Colors.black87,
                  fontSize: 14,
                ),
              ),
            ),
          ),
        FilledButton(
          key: const ValueKey('manual-arxiv-submit'),
          onPressed: _busy ? null : _checkAndSubmit,
          child: const Text('Periksa Paper'),
        ),
        if (_needsConfirmation) ...[
          const SizedBox(height: 8),
          FilledButton.tonal(
            key: const ValueKey('manual-arxiv-confirm-withdrawn'),
            onPressed: _busy ? null : () => _submit(confirmed: true),
            child: const Text('Tetap Lanjutkan Pembuatan Laporan'),
          ),
        ],
      ],
    ),
  );
}
