// Bagian dari core_workflow_screens.dart: layar triase kanonik yang menghormati training_help.
// Layar memakai komponen bersama core/ui dan token tema aktif tanpa warna mentah.

part of 'core_workflow_screens.dart';

/// Layar Review paper dengan aksi accept, defer, reject, dan undo.
class CoreTriageWorkflowScreen extends StatefulWidget {
  /// Membuat layar triase untuk satu paper dengan callback permintaan laporan.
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
  State<CoreTriageWorkflowScreen> createState() =>
      _CoreTriageWorkflowScreenState();
}

class _CoreTriageWorkflowScreenState extends State<CoreTriageWorkflowScreen> {
  final TextEditingController _score = TextEditingController();
  CoreWorkflowResult<WorkflowPaper>? _result;
  String _message = 'Loading paper...';
  String? _undoToken;
  bool? _trainingHelp;
  bool _busy = false;
  bool _hasError = false;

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
    final paperResult = await widget.repository.loadPaper(widget.paperId);
    final trainingResult = await widget.repository.loadTrainingHelp();
    if (!mounted) return;
    setState(() {
      _result = paperResult;
      if (trainingResult.isReady) {
        _trainingHelp = trainingResult.value;
        _hasError = false;
        _message = _trainingHelp!
            ? 'Manual scoring is active. Enter an interest score from 1 to 10.'
            : 'Automatic scoring is active.';
      } else {
        _trainingHelp = null;
        _hasError = true;
        _message = trainingResult.message.isEmpty
            ? 'Scoring settings could not be loaded.'
            : trainingResult.message;
      }
    });
  }

  Future<void> _submit(String action) async {
    final paper = _result?.value;
    final trainingHelp = _trainingHelp;
    if (paper == null || _busy) return;
    if (trainingHelp == null) {
      setState(() {
        _hasError = true;
        _message =
            'Scoring settings are unavailable. Refresh before reviewing.';
      });
      return;
    }
    // Mode manual wajib mengirim skor; mode proxy wajib mengosongkan skor.
    final score = trainingHelp ? int.tryParse(_score.text.trim()) : null;
    if (trainingHelp && (score == null || score < 1 || score > 10)) {
      setState(() {
        _hasError = true;
        _message = 'Enter an interest score from 1 to 10.';
      });
      return;
    }
    setState(() {
      _busy = true;
      _hasError = false;
      _message = 'Saving decision...';
    });
    final result = await widget.repository.submitTriage(
      paper: paper,
      action: action,
      interestScore: score,
      useProxyScore: !trainingHelp,
    );
    if (!mounted) return;
    setState(() {
      _busy = false;
      _undoToken = result.value?.undoToken;
      _hasError = !result.isReady;
      _message = _messageFor(result);
    });
    if (result.isReady && action == 'accept') {
      widget.onReportRequested(paper.id);
    }
  }

  Future<void> _undo() async {
    final token = _undoToken;
    if (token == null || _busy) return;
    setState(() {
      _busy = true;
      _hasError = false;
      _message = 'Undoing decision...';
    });
    final result = await widget.repository.undoTriage(
      paperId: widget.paperId,
      undoToken: token,
    );
    if (mounted) {
      setState(() {
        _busy = false;
        _undoToken = result.isReady ? null : token;
        _hasError = !result.isReady;
        _message = result.isReady ? 'Decision undone.' : _messageFor(result);
      });
    }
  }

  /// Judul mode scoring sesuai hasil pengaturan training_help.
  String get _modeTitle {
    if (_trainingHelp == true) return 'Manual scoring mode';
    if (_trainingHelp == false) return 'Automatic scoring mode';
    return 'Scoring mode unavailable';
  }

  /// Penjelasan ringkas mode scoring yang sedang aktif.
  String get _modeDescription {
    if (_trainingHelp == true) return 'Enter an interest score from 1 to 10.';
    if (_trainingHelp == false) {
      return 'The system will calculate the interest score.';
    }
    return 'Refresh scoring settings from Core.';
  }

  @override
  Widget build(BuildContext context) {
    final result = _result;
    if (result == null) {
      return const Scaffold(body: Center(child: CircularProgressIndicator()));
    }
    final tokens = context.appThemeTokens;
    return Scaffold(
      appBar: AppBar(title: const Text('Paper review')),
      body: _CoreResultSurface<WorkflowPaper>(
        result: result,
        emptyLabel: 'Paper not found',
        emptyMessage: 'This paper is unavailable in the current workspace.',
        builder: (paper) {
          final translationNotice = translationStatusNotice(
            paper.translationStatus,
          );
          return ListView(
            padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 16),
            physics: const AlwaysScrollableScrollPhysics(),
            children: <Widget>[
              Text(
                paper.title,
                style: TextStyle(
                  fontSize: 22,
                  fontWeight: FontWeight.w800,
                  height: 1.3,
                  color: tokens.ink,
                ),
              ),
              const SizedBox(height: 8),
              Row(
                children: <Widget>[
                  Icon(Icons.people_outline, size: 16, color: tokens.inkSoft),
                  const SizedBox(width: 6),
                  Expanded(
                    child: Text(
                      'Authors: ${paper.authors.join(', ')}',
                      style: TextStyle(
                        fontSize: 14,
                        fontWeight: FontWeight.w500,
                        color: tokens.ink2,
                      ),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 16),
              const AppSectionHeader(title: 'Paper abstract'),
              Text(
                paper.abstractText,
                style: TextStyle(fontSize: 14, height: 1.5, color: tokens.ink),
              ),
              if (translationNotice != null) ...<Widget>[
                const SizedBox(height: 8),
                Text(
                  translationNotice,
                  key: const ValueKey('core-triage-translation-status'),
                  style: TextStyle(
                    fontSize: 12,
                    fontStyle: FontStyle.italic,
                    color: tokens.inkSoft,
                  ),
                ),
              ],
              const SizedBox(height: 16),
              AppSectionHeader(
                key: const ValueKey('core-triage-mode'),
                title: _modeTitle,
              ),
              Text(
                _modeDescription,
                style: TextStyle(fontSize: 13, color: tokens.ink2),
              ),
              if (_trainingHelp == true) ...<Widget>[
                const SizedBox(height: 12),
                AppTextField(
                  key: const ValueKey('core-triage-score'),
                  label: 'Interest score (1-10)',
                  hint: 'Enter a number from 1 to 10',
                  controller: _score,
                  keyboardType: TextInputType.number,
                ),
              ],
              const SizedBox(height: 12),
              AppStatusBanner(
                key: const ValueKey('core-triage-status'),
                message: _message,
                tone: _hasError ? AppStatusTone.error : AppStatusTone.info,
              ),
              const SizedBox(height: 16),
              Wrap(
                spacing: 10,
                runSpacing: 8,
                children: <Widget>[
                  AppPrimaryButton(
                    key: const ValueKey('core-triage-accept'),
                    label: 'Accept',
                    icon: Icons.check_circle_outline,
                    onPressed: _busy ? null : () => _submit('accept'),
                  ),
                  AppPrimaryButton(
                    key: const ValueKey('core-triage-defer'),
                    label: 'Defer',
                    icon: Icons.pause_circle_outline,
                    tone: AppButtonTone.secondary,
                    onPressed: _busy ? null : () => _submit('defer'),
                  ),
                  AppPrimaryButton(
                    key: const ValueKey('core-triage-reject'),
                    label: 'Reject',
                    icon: Icons.close_rounded,
                    tone: AppButtonTone.secondary,
                    onPressed: _busy ? null : () => _submit('reject'),
                  ),
                  if (_undoToken != null)
                    AppTextLink(
                      key: const ValueKey('core-triage-undo'),
                      label: 'Undo',
                      icon: Icons.undo,
                      onPressed: _busy ? null : _undo,
                    ),
                ],
              ),
            ],
          );
        },
      ),
    );
  }
}
