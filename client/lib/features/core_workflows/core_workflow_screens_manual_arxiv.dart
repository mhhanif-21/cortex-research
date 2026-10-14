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
      setState(() => _message = 'Enter an arXiv ID or link first.');
      return;
    }
    setState(() {
      _busy = true;
      _message = 'Checking paper and document source availability...';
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
            : 'Could not check the paper on arXiv.';
      });
      _showErrorDialog(
        title: 'Paper Check Failed',
        message: previewResult.message.isNotEmpty
            ? previewResult.message
            : 'The paper was not found or its metadata is currently unavailable.',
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

  /// Memuat ulang pratinjau untuk revisi arXiv yang dipilih pengguna.
  void _previewRevision(ManualArxivPreview preview, String revision) {
    _input.text = '${preview.identifier}$revision';
    _checkAndSubmit();
  }

  Future<void> _submit({required bool confirmed}) async {
    setState(() {
      _busy = true;
      _message = 'Submitting your request...';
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
        _message =
            'The paper has been withdrawn by its author. Confirmation is required to continue.';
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
      Navigator.of(
        context,
      ).pushReplacementNamed(AppRoutes.report(outcome.reportId!));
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
    appBar: AppBar(title: const Text('Add arXiv Paper')),
    body: ListView(
      padding: const EdgeInsets.all(16),
      children: <Widget>[
        TextField(
          key: const ValueKey('manual-arxiv-input'),
          controller: _input,
          enabled: !_busy,
          decoration: const InputDecoration(
            labelText: 'arXiv ID or URL',
            hintText: '2401.12345 or https://arxiv.org/abs/2401.12345',
            border: OutlineInputBorder(),
          ),
        ),
        const SizedBox(height: 12),
        DropdownButtonFormField<String>(
          key: const ValueKey('manual-arxiv-format'),
          isExpanded: true,
          initialValue: _pipelineVersion,
          decoration: const InputDecoration(
            labelText: 'Report format',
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
                  color: _busy
                      ? Theme.of(context).colorScheme.secondary
                      : Theme.of(context).colorScheme.onSurface,
                  fontSize: 14,
                ),
              ),
            ),
          ),
        FilledButton(
          key: const ValueKey('manual-arxiv-submit'),
          onPressed: _busy ? null : _checkAndSubmit,
          child: const Text('Check Paper'),
        ),
        if (_needsConfirmation) ...[
          const SizedBox(height: 8),
          FilledButton.tonal(
            key: const ValueKey('manual-arxiv-confirm-withdrawn'),
            onPressed: _busy ? null : () => _submit(confirmed: true),
            child: const Text('Continue Report Generation'),
          ),
        ],
      ],
    ),
  );
}
