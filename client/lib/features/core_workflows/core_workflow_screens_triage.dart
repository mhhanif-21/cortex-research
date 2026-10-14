// Bagian dari core_workflow_screens.dart: layar triase kanonik yang menghormati training_help.

part of 'core_workflow_screens.dart';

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
        _message = _trainingHelp!
            ? 'Manual scoring is active. Enter an interest score from 1 to 10.'
            : 'Automatic scoring is active.';
      } else {
        _trainingHelp = null;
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
      setState(
        () => _message =
            'Scoring settings are unavailable. Refresh before reviewing.',
      );
      return;
    }
    // Mode manual wajib mengirim skor; mode proxy wajib mengosongkan skor.
    final score = trainingHelp ? int.tryParse(_score.text.trim()) : null;
    if (trainingHelp && (score == null || score < 1 || score > 10)) {
      setState(() => _message = 'Enter an interest score from 1 to 10.');
      return;
    }
    setState(() {
      _busy = true;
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
        _message = result.isReady ? 'Decision undone.' : _messageFor(result);
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final result = _result;
    if (result == null) {
      return const Scaffold(body: Center(child: CircularProgressIndicator()));
    }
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
                  Icon(
                    Icons.people_outline,
                    size: 16,
                    color: Theme.of(context).colorScheme.onSurfaceVariant,
                  ),
                  const SizedBox(width: 6),
                  Expanded(
                    child: Text(
                      'Authors: ${paper.authors.join(', ')}',
                      style: TextStyle(
                        fontSize: 14,
                        color: Theme.of(context).colorScheme.onSurfaceVariant,
                        fontWeight: FontWeight.w500,
                      ),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 16),
              Card(
                elevation: 0,
                color: Theme.of(
                  context,
                ).colorScheme.surfaceContainerHighest.withAlpha(40),
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Icon(
                            Icons.description_outlined,
                            size: 16,
                            color: Theme.of(context).colorScheme.primary,
                          ),
                          const SizedBox(width: 8),
                          const Text(
                            'Paper abstract',
                            style: TextStyle(
                              fontWeight: FontWeight.bold,
                              fontSize: 14,
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 8),
                      Text(
                        paper.abstractText,
                        style: const TextStyle(fontSize: 14, height: 1.5),
                      ),
                      if (translationNotice != null) ...[
                        const SizedBox(height: 8),
                        Text(
                          translationNotice,
                          key: const ValueKey('core-triage-translation-status'),
                          style: TextStyle(
                            fontSize: 12,
                            fontStyle: FontStyle.italic,
                            color: Theme.of(
                              context,
                            ).colorScheme.onSurfaceVariant,
                          ),
                        ),
                      ],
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
                      Text(
                        _trainingHelp == true
                            ? 'Manual scoring mode'
                            : _trainingHelp == false
                            ? 'Automatic scoring mode'
                            : 'Scoring mode unavailable',
                        key: const ValueKey('core-triage-mode'),
                        style: const TextStyle(
                          fontWeight: FontWeight.bold,
                          fontSize: 14,
                        ),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        _trainingHelp == true
                            ? 'Enter an interest score from 1 to 10.'
                            : _trainingHelp == false
                            ? 'The system will calculate the interest score.'
                            : 'Refresh scoring settings from Core.',
                      ),
                      if (_trainingHelp == true) ...[
                        const SizedBox(height: 8),
                        TextField(
                          key: const ValueKey('core-triage-score'),
                          controller: _score,
                          keyboardType: TextInputType.number,
                          decoration: const InputDecoration(
                            labelText: 'Interest score (1-10)',
                            hintText: 'Enter a number from 1 to 10',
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
                    label: const Text('Accept'),
                  ),
                  OutlinedButton.icon(
                    key: const ValueKey('core-triage-defer'),
                    icon: const Icon(Icons.pause_circle_outline, size: 18),
                    onPressed: _busy ? null : () => _submit('defer'),
                    label: const Text('Defer'),
                  ),
                  OutlinedButton.icon(
                    key: const ValueKey('core-triage-reject'),
                    icon: const Icon(Icons.close_rounded, size: 18),
                    onPressed: _busy ? null : () => _submit('reject'),
                    label: const Text('Reject'),
                  ),
                  if (_undoToken != null)
                    TextButton.icon(
                      key: const ValueKey('core-triage-undo'),
                      icon: const Icon(Icons.undo, size: 18),
                      onPressed: _busy ? null : _undo,
                      label: const Text('Undo'),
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
