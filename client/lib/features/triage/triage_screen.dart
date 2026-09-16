// Purpose: render the guarded triage detail flow and accessible action controls.
// Boundary: actions write only to the injected local outbox in S6-T04.

import 'package:flutter/material.dart';

import '../today/today_models.dart';
import 'triage_models.dart';
import 'triage_view_model.dart';

class TriageScreen extends StatefulWidget {
  const TriageScreen({
    super.key,
    required this.viewModel,
    this.onReportGenerationRequested,
  });

  final TriageViewModel viewModel;
  final ValueChanged<String>? onReportGenerationRequested;

  @override
  State<TriageScreen> createState() => _TriageScreenState();
}

class _TriageScreenState extends State<TriageScreen> {
  final TextEditingController _scoreController = TextEditingController();

  TriageViewModel get viewModel => widget.viewModel;

  @override
  void initState() {
    super.initState();
    viewModel.addListener(_onStateChanged);
  }

  @override
  void dispose() {
    viewModel.removeListener(_onStateChanged);
    _scoreController.dispose();
    super.dispose();
  }

  void _onStateChanged() {
    if (mounted) setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    final state = viewModel.state;
    return Scaffold(
      appBar: AppBar(title: const Text('Tinjauan Paper'), leading: const BackButton()),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: <Widget>[
          Text(
            state.paper.title,
            style: const TextStyle(fontSize: 22, fontWeight: FontWeight.bold),
          ),
          const SizedBox(height: 8),
          Text('Penulis: ${state.paper.authors}'),
          Text('Kategori: ${state.paper.category}'),
          Text('Topik: ${state.paper.topic}'),
          const SizedBox(height: 16),
          const Text('Abstrak', style: TextStyle(fontWeight: FontWeight.bold)),
          const SizedBox(height: 4),
          Text(state.paper.abstractSnippet),
          const SizedBox(height: 16),
          if (viewModel.trainingHelpEnabled) ...[
            TextField(
              key: const ValueKey('triage-score-field'),
              controller: _scoreController,
              keyboardType: TextInputType.number,
              decoration: InputDecoration(
                labelText: 'Skor minat (1-10)',
                errorText: state.validationError,
              ),
            ),
            const SizedBox(height: 16),
          ] else
            const Text('Skor proxy aktif; skor manual tidak wajib.'),
          Semantics(
            liveRegion: true,
            label: state.statusMessage,
            child: Card(
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Text(
                  state.statusMessage,
                  key: const ValueKey('triage-status'),
                ),
              ),
            ),
          ),
          const SizedBox(height: 16),
          _buildActionBar(state),
        ],
      ),
    );
  }

  Widget _buildActionBar(TriageViewState state) {
    final isFinal = state.paper.status.isFinal;
    final disabled = isFinal || state.isBusy || state.showUndo;
    return Semantics(
      container: true,
      label: isFinal
          ? 'Paper final; aksi triase dikunci'
          : 'Aksi triase: Terima, Tolak, atau Tunda',
      child: Wrap(
        spacing: 8,
        runSpacing: 8,
        children: <Widget>[
          FilledButton(
            key: const ValueKey('triage-accept'),
            onPressed: disabled ? null : _acceptAndCreateReport,
            child: const Text('Terima'),
          ),
          OutlinedButton(
            key: const ValueKey('triage-reject'),
            onPressed: disabled
                ? null
                : () => _submitWithUndo(TriageAction.reject),
            child: const Text('Tolak'),
          ),
          OutlinedButton(
            key: const ValueKey('triage-defer'),
            onPressed: disabled
                ? null
                : () => _submitWithUndo(TriageAction.defer),
            child: const Text('Tunda'),
          ),
          if (state.showUndo)
            TextButton(
              key: const ValueKey('triage-undo'),
              onPressed: viewModel.undo,
              child: const Text('Urungkan'),
            ),
        ],
      ),
    );
  }

  Future<void> _acceptAndCreateReport() async {
    await viewModel.submit(
      TriageAction.accept,
      scoreText: _scoreController.text,
    );
    if (!mounted ||
        viewModel.state.paper.status != PaperStatus.accepted ||
        widget.onReportGenerationRequested == null) {
      return;
    }
    widget.onReportGenerationRequested!(viewModel.state.paper.id);
  }

  Future<void> _submitWithUndo(TriageAction action) async {
    await viewModel.submit(action, scoreText: _scoreController.text);
    if (!mounted || !viewModel.state.showUndo) return;
    ScaffoldMessenger.of(context).hideCurrentSnackBar();
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: const Text('Aksi ditunda sementara.'),
        duration: viewModel.policy.undoWindow,
        action: SnackBarAction(label: 'Undo', onPressed: viewModel.undo),
      ),
    );
  }
}
