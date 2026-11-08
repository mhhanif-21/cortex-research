/// Persetujuan eksplisit pada ringkasan terbaru sebelum publikasi format immutable.
library;

import 'package:flutter/material.dart';
import 'studio_draft_store.dart';
import 'studio_models.dart';
import 'studio_repository.dart';
import 'studio_view_model.dart';
import 'format_rules_view.dart';

/// Menjaga ringkasan yang disetujui pengguna agar tidak tertukar versi room baru.
class StudioReviewScreen extends StatefulWidget {
  /// Mengikat persetujuan ke snapshot yang sudah dilihat dari percakapan.
  const StudioReviewScreen({
    super.key,
    required this.repository,
    required this.snapshot,
    required this.accountId,
    required this.isAccountActive,
    this.store,
  });
  final StudioRepository repository;
  final StudioRoom snapshot;
  final String accountId;
  final bool Function() isAccountActive;
  final StudioDraftStore? store;

  @override
  State<StudioReviewScreen> createState() => _StudioReviewScreenState();
}

class _StudioReviewScreenState extends State<StudioReviewScreen>
    with WidgetsBindingObserver {
  late final StudioViewModel _model;
  bool _agreed = false;
  bool _submitted = false;
  bool _popped = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _model = StudioViewModel(
      repository: widget.repository,
      store: widget.store ?? StudioDraftStore(),
      accountId: widget.accountId,
      roomId: widget.snapshot.id,
      isAccountActive: widget.isAccountActive,
    );
    _model.addListener(_changed);
    _model.initialize();
  }

  /// Menutup layar hanya setelah checkpoint publikasi benar-benar tersimpan.
  void _changed() {
    if (!mounted) return;
    if (_submitted &&
        !_popped &&
        _model.room?.state == 'published' &&
        _model.room?.summary?['summary_hash'] ==
            widget.snapshot.summary?['summary_hash']) {
      _popped = true;
      Navigator.of(context).pop(true);
      return;
    }
    if (_submitted && _model.command?.status == 'failed') _submitted = false;
    setState(() {});
  }

  /// Memakai hash snapshot yang dibaca dan versi room yang masih sama.
  Future<void> _publish() async {
    if (!_agreed || _model.room == null || _model.submitting || _submitted) {
      return;
    }
    final summary = widget.snapshot.summary;
    if (summary == null ||
        _model.room!.summary?['summary_hash'] != summary['summary_hash']) {
      return;
    }
    setState(() => _submitted = true);
    await _model.submit('publish', {
      'specification_hash': summary['spec_hash'],
      'summary_hash': summary['summary_hash'],
    });
    if (mounted && _model.error != null) setState(() => _submitted = false);
  }

  /// Mengamati ulang publikasi yang diterima tanpa menggandakan intent sebelumnya.
  Future<void> _retryPublish() async {
    setState(() => _submitted = true);
    await _model.retrySubmission();
    if (mounted && _model.error != null) setState(() => _submitted = false);
  }

  /// Mengikuti foreground aplikasi tanpa menghentikan job server ketika Back.
  @override
  void didChangeAppLifecycleState(AppLifecycleState state) =>
      _model.setForeground(state == AppLifecycleState.resumed);

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _model.removeListener(_changed);
    _model.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final stale =
        _model.room != null &&
        _model.room!.summary?['summary_hash'] !=
            widget.snapshot.summary?['summary_hash'];
    final busy = _model.submitting || _model.command?.isActive == true;
    return Scaffold(
      appBar: AppBar(title: const Text('Review format')),
      body: SafeArea(
        child: Column(
          children: [
            if (busy) const LinearProgressIndicator(),
            Expanded(
              child: SingleChildScrollView(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    const Text(
                      'Check the section rules and examples before saving. Saving creates a format you can choose later.',
                    ),
                    const SizedBox(height: 16),
                    if (widget.snapshot.specification != null)
                      FormatRulesView(
                        specification: widget.snapshot.specification!,
                      ),
                    const SizedBox(height: 16),
                    CheckboxListTile(
                      contentPadding: EdgeInsets.zero,
                      value: _agreed,
                      title: const Text(
                        'I have reviewed the examples and these rules.',
                      ),
                      onChanged: busy
                          ? null
                          : (value) => setState(() => _agreed = value ?? false),
                    ),
                    if (stale)
                      const Text(
                        'This format changed. Return to the conversation and review the latest rules.',
                      ),
                    if (_model.error != null)
                      const Text(
                        'The format could not be saved. Your draft is kept.',
                      ),
                    if (_model.hasUncertainSubmission)
                      TextButton(
                        onPressed: busy ? null : _retryPublish,
                        child: const Text('Retry saving'),
                      ),
                  ],
                ),
              ),
            ),
            Padding(
              padding: const EdgeInsets.all(16),
              child: SizedBox(
                width: double.infinity,
                child: FilledButton(
                  onPressed:
                      !_agreed ||
                          stale ||
                          busy ||
                          _model.room == null ||
                          _model.hasUncertainSubmission
                      ? null
                      : _publish,
                  child: Text(busy ? 'Saving…' : 'Save format'),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
