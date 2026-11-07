// Part of core_workflow_screens: layar pengajuan paper arXiv manual.
// Setiap state visual diturunkan dari respons pratinjau dan submit nyata tanpa nilai pura-pura.

part of 'core_workflow_screens.dart';

/// Layar Add Paper arXiv dengan shell input, pratinjau, dan alur submit nyata.
class ManualArxivScreen extends StatefulWidget {
  /// Membuat layar Add Paper dengan repositori alur kerja dan pengaturan opsional.
  const ManualArxivScreen({
    super.key,
    required this.repository,
    this.settingsRepository,
    this.onExampleSelected,
    this.formatRepository,
    this.onCreateFormat,
  });

  final CoreWorkflowRepository repository;
  final StudioRepository? formatRepository;
  final Future<void> Function()? onCreateFormat;
  final ValueChanged<ManualArxivPreview>? onExampleSelected;

  /// Sumber format default dari pengaturan server; opsional agar kompatibel.
  final CoreSettingsWorkflowRepository? settingsRepository;

  @override
  State<ManualArxivScreen> createState() => _ManualArxivScreenState();
}

class _ManualArxivScreenState extends State<ManualArxivScreen> {
  final TextEditingController _input = TextEditingController();
  AddPaperStage _stage = AddPaperStage.idle;
  ManualArxivPreview? _preview;
  AddPaperSubmission? _submission;
  String _pipelineVersion = htmlSinglePaperV2;
  ReportFormatOption? _selectedFormat;
  String _defaultFormatName = 'Default format';
  String _message = '';
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    if (widget.onExampleSelected == null) _loadDefaultFormat();
  }

  @override
  void dispose() {
    _input.dispose();
    super.dispose();
  }

  /// Memuat format default dari pengaturan server tanpa memblokir layar.
  Future<void> _loadDefaultFormat() async {
    final repository = widget.settingsRepository;
    if (repository == null) return;
    try {
      final data = await repository.load();
      if (!mounted || _stage != AddPaperStage.idle) return;
      final catalog = widget.formatRepository;
      if (catalog != null) {
        final formats = await catalog.catalog();
        if (!mounted) return;
        final key =
            data.settings.defaultCustomFormatId ??
            data.settings.defaultPipelineVersion;
        for (final format in formats.value ?? const <ReportFormatOption>[]) {
          if (format.reference.identity.key == key) {
            setState(() => _defaultFormatName = format.name);
          }
        }
      }
      final version = data.settings.defaultPipelineVersion;
      if (supportedPipelineVersions.contains(version)) {
        setState(() => _pipelineVersion = version);
      }
    } catch (_) {
      return;
    }
  }

  /// Memeriksa masukan arXiv dan menampilkan pratinjau nyata.
  Future<void> _check() async {
    if (_busy) return;
    final input = _input.text.trim();
    if (input.isEmpty || !isArxivInput(input)) {
      setState(() {
        _stage = AddPaperStage.invalid;
        _preview = null;
        _message = 'We could not recognize that. Enter an arXiv ID or link.';
      });
      return;
    }
    setState(() {
      _busy = true;
      _stage = AddPaperStage.checking;
      _preview = null;
      _message = '';
    });
    final result = await widget.repository.previewManualArxiv(
      input: input,
      pipelineVersion: widget.formatRepository == null
          ? _pipelineVersion
          : null,
      formatReference: _selectedFormat?.reference,
    );
    if (!mounted) return;
    final preview = result.value;
    if (!result.isReady || preview == null) {
      setState(() {
        _busy = false;
        _stage = result.state == CoreWorkflowState.empty
            ? AddPaperStage.notFound
            : AddPaperStage.failure;
        _message = result.message.isNotEmpty
            ? result.message
            : 'Could not check this paper on arXiv.';
      });
      return;
    }
    setState(() {
      _busy = false;
      _preview = preview;
      _stage = _stageForPreview(preview);
      _message = preview.message ?? '';
    });
  }

  /// Menentukan tahap visual dari status duplikat dan ketersediaan HTML nyata.
  AddPaperStage _stageForPreview(ManualArxivPreview preview) {
    if (widget.onExampleSelected != null) {
      return preview.hasHtmlSource
          ? AddPaperStage.found
          : AddPaperStage.noSource;
    }
    switch (preview.existingStatus) {
      case 'ready':
        return AddPaperStage.duplicateReady;
      case 'processing':
        return AddPaperStage.duplicateProcessing;
      case 'deferred':
        return AddPaperStage.duplicateDeferred;
      case 'excluded':
        return AddPaperStage.excluded;
    }
    if (!preview.hasHtmlSource) return AddPaperStage.noSource;
    return AddPaperStage.found;
  }

  /// Memuat ulang pratinjau untuk revisi arXiv yang dipilih pengguna.
  void _previewRevision(ManualArxivPreview preview, String revision) {
    _input.text = '${preview.identifier}$revision';
    _check();
  }

  /// Mengikat perubahan draft format dari bagian library yang sama.
  void _updateFormat(VoidCallback action) => setState(action);

  /// Memilih format pipeline laporan yang akan dikirim saat submit.
  void _selectFormat(String version) {
    if (_busy || version == _pipelineVersion) return;
    setState(() => _pipelineVersion = version);
  }

  /// Menjalankan submit setelah konfirmasi withdrawn bila diperlukan.
  Future<void> _generate() async {
    if (_busy) return;
    final preview = _preview;
    if (preview == null) return;
    if (preview.withdrawn) {
      final confirmed = await showAppConfirmDialog(
        context,
        title: 'Paper has been withdrawn',
        message: widget.onExampleSelected != null
            ? 'This paper was withdrawn by its author on arXiv. Use it as an example anyway?'
            : 'This paper was withdrawn by its author on arXiv. Generate the report anyway?',
        confirmLabel: 'Continue',
      );
      if (!mounted || !confirmed) return;
      if (_selectExample(preview)) return;
      await _submit(confirmed: true);
      return;
    }
    if (_selectExample(preview)) return;
    await _submit(confirmed: false);
  }

  /// Mengembalikan revisi hasil preview tanpa membuat laporan atau mengubah status paper.
  bool _selectExample(ManualArxivPreview preview) {
    final select = widget.onExampleSelected;
    if (select == null) return false;
    setState(() => _busy = true);
    select(preview);
    return true;
  }

  /// Mengirim pengajuan manual dan memetakan hasil nyata ke state layar.
  Future<void> _submit({required bool confirmed}) async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _stage = AddPaperStage.submitting;
      _message = '';
    });
    final result = await widget.repository.submitManualArxiv(
      input: _input.text,
      withdrawnConfirmation: confirmed,
      pipelineVersion: widget.formatRepository == null
          ? _pipelineVersion
          : null,
      formatReference: _selectedFormat?.reference,
    );
    if (!mounted) return;
    if (result.state == CoreWorkflowState.conflict && !confirmed) {
      final wantsContinue = await showAppConfirmDialog(
        context,
        title: 'Paper has been withdrawn',
        message: result.message.isNotEmpty
            ? result.message
            : 'This paper was withdrawn by its author. Continue anyway?',
        confirmLabel: 'Continue',
      );
      if (!mounted) return;
      if (wantsContinue) {
        await _submit(confirmed: true);
      } else {
        setState(() {
          _busy = false;
          _stage = AddPaperStage.found;
        });
      }
      return;
    }
    final outcome = result.value;
    if (!result.isReady || outcome == null) {
      setState(() {
        _busy = false;
        _stage = AddPaperStage.failure;
        _message = result.message.isNotEmpty
            ? result.message
            : 'We could not submit this paper.';
      });
      return;
    }
    if (outcome.outcome == 'redirect' && outcome.reportId != null) {
      Navigator.of(
        context,
      ).pushReplacementNamed(AppRoutes.report(outcome.reportId!));
      return;
    }
    if (outcome.outcome == 'deferred') {
      // Backend menandai deferred tepat saat kuota harian habis.
      setState(() {
        _busy = false;
        _stage = AddPaperStage.dailyLimit;
      });
      return;
    }
    final preview = _preview!;
    setState(() {
      _busy = false;
      _submission = AddPaperSubmission(
        preview: preview,
        pipelineVersion: _pipelineVersion,
        paperId: outcome.paperId,
        jobId: outcome.jobId,
      );
    });
  }

  /// Membuka laporan yang sudah ada memakai report_id nyata.
  void _openReport(String? reportId) {
    if (reportId == null) return;
    Navigator.of(context).pushNamed(AppRoutes.report(reportId));
  }

  /// Membuka Activity untuk memantau job yang sedang berjalan.
  void _openActivity() {
    Navigator.of(context).pushNamed(AppRoutes.pending);
  }

  /// Mengganti layar Add Paper dengan Activity setelah submit sukses.
  void _viewActivityFromSubmitted() {
    Navigator.of(context).pushReplacementNamed(AppRoutes.pending);
  }

  @override
  Widget build(BuildContext context) {
    final submission = _submission;
    if (submission != null) {
      return Scaffold(
        appBar: AppBar(title: const Text('Add paper')),
        body: SafeArea(
          child: AddPaperSubmittedView(
            submission: submission,
            onViewActivity: _viewActivityFromSubmitted,
            onDone: () => Navigator.of(context).maybePop(),
          ),
        ),
      );
    }
    return Scaffold(
      appBar: AppBar(title: const Text('Add paper')),
      body: SafeArea(
        child: Column(
          children: <Widget>[
            Expanded(
              child: SingleChildScrollView(
                padding: const EdgeInsets.fromLTRB(20, 12, 20, 16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: <Widget>[
                    _inputField(),
                    const SizedBox(height: 12),
                    AppPrimaryButton(
                      key: const ValueKey('manual-arxiv-submit'),
                      label: 'Check paper',
                      onPressed: _busy ? null : _check,
                      loading: _stage == AddPaperStage.checking,
                      expand: true,
                    ),
                    const SizedBox(height: 16),
                    ..._stateViews(),
                  ],
                ),
              ),
            ),
            _bottomBar(),
          ],
        ),
      ),
    );
  }

  /// Membangun kolom masukan arXiv dengan error inline saat format salah.
  Widget _inputField() {
    return AppTextField(
      key: const ValueKey('manual-arxiv-input'),
      label: 'Paper link or arXiv ID',
      controller: _input,
      hint: 'https://arxiv.org/abs/2610.04821 or 2610.04821',
      enabled: !_busy,
      errorText: _stage == AddPaperStage.invalid ? _message : null,
      keyboardType: TextInputType.url,
      textInputAction: TextInputAction.search,
      onSubmitted: (_) => _check(),
    );
  }

  /// Menyusun daftar tampilan state sesuai tahap layar saat ini.
  List<Widget> _stateViews() {
    final preview = _preview;
    switch (_stage) {
      case AddPaperStage.idle:
        return const <Widget>[];
      case AddPaperStage.checking:
        return const <Widget>[AppSkeletonList(rows: 3)];
      case AddPaperStage.submitting:
        return const <Widget>[LinearProgressIndicator()];
      case AddPaperStage.invalid:
        return const <Widget>[_AcceptedFormatsCard()];
      case AddPaperStage.notFound:
        return <Widget>[
          _InfoCard(
            key: const ValueKey('manual-arxiv-not-found'),
            icon: Icons.search_off,
            title: 'No paper found',
            message: _message.isEmpty
                ? 'arXiv has no paper with this ID.'
                : _message,
          ),
        ];
      case AddPaperStage.failure:
        return <Widget>[
          AppStatusBanner(
            key: const ValueKey('manual-arxiv-failure'),
            tone: AppStatusTone.error,
            message: _message,
          ),
        ];
      case AddPaperStage.excluded:
        return <Widget>[
          if (preview != null) _PaperSummaryCard(preview: preview),
          _InfoCard(
            key: const ValueKey('manual-arxiv-excluded'),
            icon: Icons.block,
            title: 'Paper is excluded',
            message: _message.isEmpty
                ? 'This paper is in your permanent exclusions.'
                : _message,
          ),
        ];
      case AddPaperStage.noSource:
        return <Widget>[
          if (preview != null) _PaperSummaryCard(preview: preview),
          _InfoCard(
            key: const ValueKey('manual-arxiv-no-source'),
            icon: Icons.description_outlined,
            title: 'Full report not available',
            message:
                'Cortex reads the HTML version of a paper. This one only has a PDF, '
                'so a full report is not possible. Tables, figures, and method '
                'details cannot be extracted from it.',
          ),
        ];
      case AddPaperStage.duplicateReady:
      case AddPaperStage.duplicateProcessing:
      case AddPaperStage.duplicateDeferred:
        return <Widget>[
          if (preview != null) _PaperSummaryCard(preview: preview),
          if (preview != null) _duplicateView(preview),
        ];
      case AddPaperStage.dailyLimit:
        return <Widget>[
          if (preview != null) _PaperSummaryCard(preview: preview),
          const _DailyLimitCard(),
        ];
      case AddPaperStage.found:
        return <Widget>[
          if (preview != null) _PaperSummaryCard(preview: preview),
          if (preview != null) ..._foundViews(preview),
        ];
    }
  }

  /// Membangun tampilan paper ditemukan beserta pemilih versi dan format.
  List<Widget> _foundViews(ManualArxivPreview preview) {
    return <Widget>[
      if (preview.versionOptions.isNotEmpty) ...<Widget>[
        const SizedBox(height: 16),
        _VersionPicker(
          preview: preview,
          enabled: !_busy,
          onSelected: (revision) => _previewRevision(preview, revision),
        ),
      ],
      const SizedBox(height: 16),
      _AbstractSection(preview: preview),
      const SizedBox(height: 20),
      if (widget.onExampleSelected == null && widget.formatRepository != null)
        _dynamicFormatPicker(),
      if (widget.onExampleSelected == null && widget.formatRepository == null)
        _FormatPicker(
          selected: _pipelineVersion,
          enabled: !_busy,
          onSelected: _selectFormat,
        ),
    ];
  }

  /// Membangun kartu aksi duplikat memakai ID respons nyata.
  Widget _duplicateView(ManualArxivPreview preview) {
    final (title, message) = switch (_stage) {
      AddPaperStage.duplicateReady => (
        'Report already available',
        'A report for this paper already exists. Open it instead of generating a new one.',
      ),
      AddPaperStage.duplicateProcessing => (
        'Paper is processing',
        'This paper is being processed right now. Track it from Activity.',
      ),
      _ => (
        'Paper is in Activity',
        'This paper is saved in your Activity list. Start its report from there.',
      ),
    };
    final isReady = _stage == AddPaperStage.duplicateReady;
    return _InfoCard(
      key: const ValueKey('manual-arxiv-duplicate'),
      icon: Icons.copy_all_outlined,
      title: title,
      message: message,
      actionKey: ValueKey(
        'manual-arxiv-duplicate-${isReady ? 'open' : 'activity'}',
      ),
      actionLabel: isReady ? 'Open existing report' : 'View in Activity',
      onAction: isReady ? () => _openReport(preview.reportId) : _openActivity,
    );
  }

  /// Membangun bilah aksi bawah sesuai tahap layar.
  Widget _bottomBar() {
    if (_stage == AddPaperStage.found || _stage == AddPaperStage.submitting) {
      return _ActionBar(
        hint: widget.onExampleSelected == null
            ? "You can leave this screen. We'll notify you when it's ready."
            : "Use this paper as an example without creating a report.",
        buttonKey: const ValueKey('manual-arxiv-generate'),
        label: widget.onExampleSelected == null
            ? 'Generate report'
            : 'Use example',
        loading: _stage == AddPaperStage.submitting,
        onPressed: _busy ? null : _generate,
      );
    }
    if (_stage == AddPaperStage.idle) {
      return const _ActionBar(
        hint: 'Enter a paper link or arXiv ID to continue.',
      );
    }
    return const SizedBox.shrink();
  }
}
