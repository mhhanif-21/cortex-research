// Purpose: render the release-only Core workflows without local fake state.
// Boundary: every visual state is derived from a typed Core result; network
// failure never turns into a fabricated successful workflow.

import 'package:flutter/material.dart';

import '../../core/navigation/app_routes.dart';
import '../../core/widgets/status_view.dart';
import '../notifications/notification_deeplink.dart';
import '../notifications/notification_models.dart';
import 'core_workflow_repository.dart';

class CoreTodayWorkflowScreen extends StatefulWidget {
  const CoreTodayWorkflowScreen({
    super.key,
    required this.repository,
    required this.onTriageRequested,
    this.targetDate,
  });

  final CoreWorkflowRepository repository;
  final ValueChanged<String> onTriageRequested;
  final String? targetDate;

  @override
  State<CoreTodayWorkflowScreen> createState() => _CoreTodayWorkflowScreenState();
}

class _CoreTodayWorkflowScreenState extends State<CoreTodayWorkflowScreen> {
  CoreWorkflowResult<List<WorkflowPaper>> _result =
      CoreWorkflowResult<List<WorkflowPaper>>.empty();
  bool _loading = true;
  String? _targetDate;
  bool _initializedArgs = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_initializedArgs) {
      _initializedArgs = true;
      final args = ModalRoute.of(context)?.settings.arguments;
      if (args is String && args.isNotEmpty && _targetDate == null) {
        _targetDate = args;
        _load();
      }
    }
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    final target = widget.targetDate ?? _targetDate;
    final result = await widget.repository.loadToday(targetDate: target);
    if (mounted) setState(() { _result = result; _loading = false; });
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('Today'),
      actions: <Widget>[
        IconButton(
          key: const ValueKey('core-today-refresh'),
          tooltip: 'Perbarui',
          onPressed: _loading ? null : _load,
          icon: const Icon(Icons.refresh),
        ),
      ],
    ),
    body: _loading
        ? const Center(child: CircularProgressIndicator())
        : _result.state == CoreWorkflowState.empty
            ? Center(
                child: Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 24),
                  child: Column(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      const StatusView(
                        label: 'Today kosong',
                        message: 'Belum ada paper untuk hari ini. Anda dapat memeriksa paper tertunda atau menjelajahi paper baru.',
                        icon: Icons.inbox_outlined,
                      ),
                      const SizedBox(height: 20),
                      FilledButton.icon(
                        onPressed: () => Navigator.of(context).pushNamed(AppRoutes.pending),
                        icon: const Icon(Icons.schedule),
                        label: const Text('Buka Paper Tertunda'),
                      ),
                      const SizedBox(height: 10),
                      OutlinedButton.icon(
                        onPressed: () => Navigator.of(context).pushNamed(AppRoutes.explore),
                        icon: const Icon(Icons.explore_outlined),
                        label: const Text('Jelajahi Paper Terbaru'),
                      ),
                      const SizedBox(height: 10),
                      OutlinedButton.icon(
                        onPressed: () => Navigator.of(context).pushNamed(AppRoutes.library),
                        icon: const Icon(Icons.menu_book_outlined),
                        label: const Text('Pustaka Laporan'),
                      ),
                    ],
                  ),
                ),
              )
            : _CoreResultSurface<List<WorkflowPaper>>(
                result: _result,
                emptyLabel: 'Today kosong',
                emptyMessage: 'Belum ada paper untuk hari ini.',
            builder: (papers) => ListView(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
              physics: const AlwaysScrollableScrollPhysics(),
              children: <Widget>[
                Row(
                  children: [
                    Icon(Icons.auto_stories_outlined, size: 18, color: Theme.of(context).colorScheme.primary),
                    const SizedBox(width: 8),
                    Text(
                      '${papers.length} paper tersedia',
                      key: const ValueKey('core-today-progress'),
                      style: TextStyle(
                        fontSize: 15,
                        fontWeight: FontWeight.w700,
                        color: Theme.of(context).colorScheme.primary,
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                ...papers.map(
                  (paper) => Card(
                    key: ValueKey('core-today-card-${paper.id}'),
                    margin: const EdgeInsets.only(bottom: 12),
                    child: InkWell(
                      borderRadius: BorderRadius.circular(12),
                      onTap: () => widget.onTriageRequested(paper.id),
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              paper.title,
                              style: const TextStyle(
                                fontSize: 16,
                                fontWeight: FontWeight.bold,
                                height: 1.3,
                              ),
                            ),
                            const SizedBox(height: 8),
                            Row(
                              children: [
                                Icon(Icons.people_outline, size: 15, color: Colors.grey.shade600),
                                const SizedBox(width: 6),
                                Expanded(
                                  child: Text(
                                    _paperSubtitle(paper),
                                    style: TextStyle(
                                      fontSize: 13,
                                      color: Colors.grey.shade700,
                                    ),
                                  ),
                                ),
                              ],
                            ),
                            const SizedBox(height: 12),
                            Row(
                              mainAxisAlignment: MainAxisAlignment.end,
                              children: [
                                Text(
                                  'Tinjau Paper',
                                  style: TextStyle(
                                    fontSize: 13,
                                    fontWeight: FontWeight.w600,
                                    color: Theme.of(context).colorScheme.primary,
                                  ),
                                ),
                                const SizedBox(width: 4),
                                Icon(
                                  Icons.chevron_right,
                                  size: 18,
                                  color: Theme.of(context).colorScheme.primary,
                                ),
                              ],
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                ),
              ],
            ),
          ),
  );
}

class CoreTriageWorkflowScreen extends StatefulWidget {
  const CoreTriageWorkflowScreen({
    super.key,
    required this.repository,
    required this.paperId,
    required this.onReportRequested,
  });

  final CoreWorkflowRepository repository;
  final String paperId;
  final ValueChanged<String> onReportRequested;

  @override
  State<CoreTriageWorkflowScreen> createState() => _CoreTriageWorkflowScreenState();
}

class _CoreTriageWorkflowScreenState extends State<CoreTriageWorkflowScreen> {
  final TextEditingController _score = TextEditingController();
  CoreWorkflowResult<WorkflowPaper>? _result;
  String _message = 'Memuat paper...';
  String? _undoToken;
  bool _useProxy = false;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _score.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    final result = await widget.repository.loadPaper(widget.paperId);
    if (mounted) setState(() { _result = result; _message = result.message; });
  }

  Future<void> _submit(String action) async {
    final paper = _result?.value;
    if (paper == null || _busy) return;
    final score = _useProxy ? null : int.tryParse(_score.text.trim());
    if (!_useProxy && (score == null || score < 1 || score > 10)) {
      setState(() => _message = 'Masukkan skor minat 1-10, atau gunakan skor proxy.');
      return;
    }
    setState(() { _busy = true; _message = 'Menyimpan keputusan...'; });
    final result = await widget.repository.submitTriage(
      paper: paper,
      action: action,
      interestScore: score,
      useProxyScore: _useProxy,
    );
    if (!mounted) return;
    setState(() { _busy = false; _undoToken = result.value?.undoToken; _message = _messageFor(result); });
    if (result.isReady && action == 'accept') {
      widget.onReportRequested(paper.id);
    }
  }

  Future<void> _undo() async {
    final token = _undoToken;
    if (token == null || _busy) return;
    setState(() { _busy = true; _message = 'Membatalkan keputusan...'; });
    final result = await widget.repository.undoTriage(
      paperId: widget.paperId,
      undoToken: token,
    );
    if (mounted) {
      setState(() {
        _busy = false;
        _undoToken = result.isReady ? null : token;
        _message = result.isReady ? 'Keputusan dibatalkan.' : _messageFor(result);
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final result = _result;
    if (result == null) return const Scaffold(body: Center(child: CircularProgressIndicator()));
    return Scaffold(
      appBar: AppBar(title: const Text('Tinjauan Paper')),
      body: _CoreResultSurface<WorkflowPaper>(
        result: result,
        emptyLabel: 'Paper tidak ditemukan',
        emptyMessage: 'Paper tidak tersedia di ruang kerja ini.',
        builder: (paper) => ListView(
          padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 16),
          physics: const AlwaysScrollableScrollPhysics(),
          children: <Widget>[
            Text(
              paper.title,
              style: const TextStyle(
                fontSize: 22,
                fontWeight: FontWeight.w800,
                letterSpacing: -0.3,
                height: 1.3,
              ),
            ),
            const SizedBox(height: 8),
            Row(
              children: [
                Icon(Icons.people_outline, size: 16, color: Colors.grey.shade600),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    'Penulis: ${paper.authors.join(', ')}',
                    style: TextStyle(
                      fontSize: 14,
                      color: Colors.grey.shade700,
                      fontWeight: FontWeight.w500,
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 16),
            Card(
              elevation: 0,
              color: Theme.of(context).colorScheme.surfaceContainerHighest.withAlpha(40),
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Icon(Icons.description_outlined, size: 16, color: Theme.of(context).colorScheme.primary),
                        const SizedBox(width: 8),
                        const Text(
                          'Abstrak Makalah',
                          style: TextStyle(fontWeight: FontWeight.bold, fontSize: 14),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                    Text(
                      paper.abstractText,
                      style: const TextStyle(fontSize: 14, height: 1.5),
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 16),
            Card(
              elevation: 0,
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    SwitchListTile(
                      key: const ValueKey('core-triage-proxy-toggle'),
                      contentPadding: EdgeInsets.zero,
                      value: _useProxy,
                      onChanged: _busy ? null : (value) => setState(() => _useProxy = value),
                      title: const Text('Gunakan skor minat proxy otomatis'),
                      subtitle: const Text('Sistem memperkirakan relevansi paper berdasarkan profil riset Anda.'),
                    ),
                    if (!_useProxy) ...[
                      const SizedBox(height: 8),
                      TextField(
                        key: const ValueKey('core-triage-score'),
                        controller: _score,
                        keyboardType: TextInputType.number,
                        decoration: const InputDecoration(
                          labelText: 'Skor minat (1-10)',
                          hintText: 'Masukkan angka 1 sampai 10',
                        ),
                      ),
                    ],
                  ],
                ),
              ),
            ),
            const SizedBox(height: 12),
            Semantics(
              liveRegion: true,
              child: Text(
                _message,
                key: const ValueKey('core-triage-status'),
                style: TextStyle(
                  fontSize: 13,
                  color: Theme.of(context).colorScheme.primary,
                  fontWeight: FontWeight.w500,
                ),
              ),
            ),
            const SizedBox(height: 16),
            Wrap(
              spacing: 10,
              runSpacing: 8,
              children: <Widget>[
                FilledButton.icon(
                  key: const ValueKey('core-triage-accept'),
                  icon: const Icon(Icons.check_circle_outline, size: 18),
                  onPressed: _busy ? null : () => _submit('accept'),
                  label: const Text('Terima'),
                ),
                OutlinedButton.icon(
                  key: const ValueKey('core-triage-defer'),
                  icon: const Icon(Icons.pause_circle_outline, size: 18),
                  onPressed: _busy ? null : () => _submit('defer'),
                  label: const Text('Tunda'),
                ),
                OutlinedButton.icon(
                  key: const ValueKey('core-triage-reject'),
                  icon: const Icon(Icons.close_rounded, size: 18),
                  onPressed: _busy ? null : () => _submit('reject'),
                  label: const Text('Tolak'),
                ),
                if (_undoToken != null)
                  TextButton.icon(
                    key: const ValueKey('core-triage-undo'),
                    icon: const Icon(Icons.undo, size: 18),
                    onPressed: _busy ? null : _undo,
                    label: const Text('Urungkan'),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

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

    final previewResult = await widget.repository.previewManualArxiv(input: text);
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

class CoreAuditScreen extends StatefulWidget {
  const CoreAuditScreen({super.key, required this.repository});

  final CoreWorkflowRepository repository;

  @override
  State<CoreAuditScreen> createState() => _CoreAuditScreenState();
}

class _CoreAuditScreenState extends State<CoreAuditScreen> {
  CoreWorkflowResult<List<AuditRecord>>? _audit;
  CoreWorkflowResult<List<WorkflowPaper>>? _rejected;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    final results = await Future.wait<Object>([
      widget.repository.loadAudit(),
      widget.repository.loadRecentRejected(),
    ]);
    if (mounted) setState(() {
      _audit = results[0] as CoreWorkflowResult<List<AuditRecord>>;
      _rejected = results[1] as CoreWorkflowResult<List<WorkflowPaper>>;
    });
  }

  String _humanizeEventType(String type) => switch(type) {
    'triage_accepted' => 'Diterima',
    'triage_rejected' => 'Ditolak',
    'triage_deferred' => 'Ditunda',
    'manual_arxiv_submitted' => 'Pengajuan Manual',
    'report_complete' => 'Laporan Selesai',
    'report_failed' => 'Laporan Gagal',
    'auto_generation' => 'Generasi Otomatis',
    _ => type.replaceAll('_', ' ').split(' ').map((w) => w.isNotEmpty ? '${w[0].toUpperCase()}${w.substring(1)}' : '').join(' '),
  };

  String _formatAuditTimestamp(DateTime dt) {
    const months = ['Jan','Feb','Mar','Apr','Mei','Jun','Jul','Agt','Sep','Okt','Nov','Des'];
    return '${dt.day} ${months[dt.month-1]} ${dt.year}, ${dt.hour.toString().padLeft(2,'0')}:${dt.minute.toString().padLeft(2,'0')} WIB';
  }

  @override
  Widget build(BuildContext context) {
    if (_audit == null || _rejected == null) {
      return const Scaffold(body: Center(child: CircularProgressIndicator()));
    }
    return Scaffold(
      appBar: AppBar(title: const Text('Riwayat Aktivitas')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: <Widget>[
          const Text('Riwayat triase 30 hari', style: TextStyle(fontWeight: FontWeight.bold)),
          _CoreResultSurface<List<AuditRecord>>(
            result: _audit!,
            emptyLabel: 'Audit kosong',
            emptyMessage: 'Belum ada keputusan triase dalam 30 hari.',
            builder: (records) => Column(
              children: records.map((record) => Card(
                child: ListTile(
                  title: Text(_humanizeEventType(record.eventType)),
                  subtitle: Text(_formatAuditTimestamp(record.createdAt)),
                ),
              )).toList(growable: false),
            ),
          ),
          const SizedBox(height: 16),
          const Text('Paper ditolak terbaru', style: TextStyle(fontWeight: FontWeight.bold)),
          _CoreResultSurface<List<WorkflowPaper>>(
            result: _rejected!,
            emptyLabel: 'Tidak ada penolakan terbaru',
            emptyMessage: 'Tidak ada paper ditolak dalam tujuh hari terakhir.',
            builder: (papers) => Column(
              children: papers.map((paper) => ListTile(title: Text(paper.title))).toList(growable: false),
            ),
          ),
        ],
      ),
    );
  }
}

class CoreNotificationWorkflowScreen extends StatefulWidget {
  const CoreNotificationWorkflowScreen({
    super.key,
    required this.repository,
    required this.session,
  });

  final CoreWorkflowRepository repository;
  final SessionState session;

  @override
  State<CoreNotificationWorkflowScreen> createState() => _CoreNotificationWorkflowScreenState();
}

class _CoreNotificationWorkflowScreenState extends State<CoreNotificationWorkflowScreen> {
  CoreWorkflowResult<List<NotificationEvent>>? _result;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    final result = await widget.repository.loadNotifications();
    if (mounted) setState(() => _result = result);
  }

  Future<void> _open(NotificationEvent event) async {
    await widget.repository.markNotificationRead(event.notificationId);
    if (!mounted) return;
    // Use the same NotificationDeepLinkAuthorizer as NotificationScreen so that
    // routing behaviour is identical in production and non-production runtimes.
    // This fixes Bug #2: old daily_list_ready notifications no longer route to
    // /today — they always open the correct dated DailyListHistoryScreen.
    final decision = NotificationDeepLinkAuthorizer().authorize(
      event.deepLink,
      widget.session,
    );
    if (!decision.isAllowed || decision.routeName == null) {
      Navigator.of(context).pushNamed('/not-found');
      return;
    }
    Navigator.of(context).pushNamed(
      decision.routeName!,
      arguments: decision.resourceId,
    );
  }

  @override
  Widget build(BuildContext context) {
    final result = _result;
    if (result == null) return const Scaffold(body: Center(child: CircularProgressIndicator()));
    return Scaffold(
      appBar: AppBar(title: const Text('Notifications')),
      body: _CoreResultSurface<List<NotificationEvent>>(
        result: result,
        emptyLabel: 'Inbox kosong',
        emptyMessage: 'Belum ada notifikasi.',
        builder: (notifications) => ListView(
          children: notifications.map((event) => ListTile(
            key: ValueKey('core-notification-${event.notificationId}'),
            title: Text(event.title),
            subtitle: Text(event.body),
            leading: Icon(event.isRead ? Icons.notifications_none : Icons.notifications_active),
            onTap: () => _open(event),
          )).toList(growable: false),
        ),
      ),
    );
  }
}

class _CoreResultSurface<T> extends StatelessWidget {
  const _CoreResultSurface({
    required this.result,
    required this.emptyLabel,
    required this.emptyMessage,
    required this.builder,
  });

  final CoreWorkflowResult<T> result;
  final String emptyLabel;
  final String emptyMessage;
  final Widget Function(T value) builder;

  @override
  Widget build(BuildContext context) {
    if (result.isReady && result.value != null) return builder(result.value as T);
    if (result.state == CoreWorkflowState.empty) {
      return StatusView(label: emptyLabel, message: emptyMessage, icon: Icons.inbox_outlined);
    }
    return StatusView(
      label: _label(result.state),
      message: result.message.isEmpty ? 'Coba lagi setelah koneksi tersedia.' : result.message,
      icon: result.state == CoreWorkflowState.unauthorized ? Icons.lock_outline : Icons.cloud_off_outlined,
    );
  }

  String _label(CoreWorkflowState state) => switch (state) {
    CoreWorkflowState.unauthorized => 'Sesi diperlukan',
    CoreWorkflowState.validation => 'Input tidak valid',
    CoreWorkflowState.conflict => 'Perubahan memerlukan konfirmasi',
    CoreWorkflowState.offline => 'Layanan tidak tersedia',
    CoreWorkflowState.failure => 'Workflow gagal',
    CoreWorkflowState.ready || CoreWorkflowState.empty => '',
  };
}

String _humanizeStatus(String status) {
  return switch (status.toLowerCase()) {
    'offered' || 'discovered' || 'pending_triage' => 'Siap Ditinjau',
    'accepted' => 'Diterima',
    'deferred' => 'Ditunda',
    'rejected' => 'Ditolak',
    'completed' => 'Laporan Siap',
    _ => status,
  };
}

String _paperSubtitle(WorkflowPaper paper) {
  final authors = paper.authors.isEmpty ? 'Penulis tidak tertera' : paper.authors.join(', ');
  final statusLabel = _humanizeStatus(paper.status);
  return '$authors · $statusLabel';
}

String _messageFor<T>(CoreWorkflowResult<T> result) {
  if (result.isReady) return 'Perubahan berhasil disimpan.';
  return result.message.isEmpty ? 'Permintaan belum dapat diselesaikan.' : result.message;
}
