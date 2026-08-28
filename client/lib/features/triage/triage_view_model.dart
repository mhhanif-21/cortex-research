// Purpose: own triage validation, local staging, undo expiry, and offline status.
// Boundary: no provider/network calls are made by this client-only MVP task.

import 'dart:async';

import 'package:flutter/foundation.dart';

import '../today/today_models.dart';
import 'core_triage_outbox.dart';
import 'triage_models.dart';

typedef TriageMutationIdFactory = String Function();

class TriageViewModel extends ChangeNotifier {
  TriageViewModel({
    required DailyPaper paper,
    required TriageOutbox outbox,
    this.trainingHelpEnabled = true,
    this.isOffline = false,
    this.policy = const TriagePolicy(),
    TriageMutationIdFactory? mutationIdFactory,
  }) : _outbox = outbox,
       _mutationIdFactory = mutationIdFactory ?? _defaultMutationId,
       _state = TriageViewState(
         paper: paper,
         isOffline: isOffline,
         statusMessage: paper.status.isFinal
             ? 'Paper berstatus ${paper.status.displayLabel}; aksi triase dikunci.'
             : 'Siap ditriase.',
       );

  final TriageOutbox _outbox;
  final bool trainingHelpEnabled;
  final bool isOffline;
  final TriagePolicy policy;
  final TriageMutationIdFactory _mutationIdFactory;
  TriageViewState _state;
  Timer? _undoTimer;

  TriageViewState get state => _state;

  Future<void> submit(
    TriageAction requestedAction, {
    String scoreText = '',
  }) async {
    if (_state.isBusy || _state.showUndo) return;

    if (_state.paper.status.isFinal) {
      _state = _state.copyWith(
        clearValidationError: true,
        statusMessage:
            'Paper berstatus ${_state.paper.status.displayLabel}; aksi triase dikunci.',
      );
      notifyListeners();
      return;
    }

    final score = _parseScore(scoreText);
    if (trainingHelpEnabled && score == null) {
      _state = _state.copyWith(
        validationError: 'Masukkan skor minat 1-10.',
        statusMessage: 'Aksi belum disimpan.',
      );
      notifyListeners();
      return;
    }

    final action =
        requestedAction == TriageAction.accept && !policy.acceptQuotaAvailable
        ? TriageAction.defer
        : requestedAction;
    final quotaMessage =
        requestedAction == TriageAction.accept && action == TriageAction.defer
        ? 'Kuota tidak tersedia. Paper dipindahkan ke Tunda.'
        : null;
    final mutation = TriageMutation(
      id: _mutationIdFactory(),
      paperId: _state.paper.id,
      action: action,
      baseVersion: 1,
      interestScore: score,
      scoreSource: trainingHelpEnabled ? 'manual' : 'proxy',
      status: TriageMutationStatus.staged,
    );

    _state = _state.copyWith(
      isBusy: true,
      clearValidationError: true,
      statusMessage: quotaMessage ?? 'Menyimpan aksi secara lokal...',
    );
    notifyListeners();
    await _outbox.stage(mutation);

    final updatedPaper = _state.paper.copyWith(status: _paperStatus(action));
    if (action == TriageAction.accept) {
      try {
        await _outbox.release(mutation.id);
      } on TriageSyncFailure catch (error) {
        _state = _state.copyWith(
          paper: updatedPaper,
          isBusy: false,
          statusMessage: '${error.message} Perubahan akan dicoba lagi.',
          clearValidationError: true,
        );
        notifyListeners();
        return;
      }
      _state = _state.copyWith(
        paper: updatedPaper,
        isBusy: false,
        statusMessage: _pendingLabel(quotaMessage),
        clearPendingMutation: true,
        showUndo: false,
      );
      notifyListeners();
      return;
    }

    _state = _state.copyWith(
      paper: updatedPaper,
      isBusy: false,
      pendingMutationId: mutation.id,
      showUndo: true,
      statusMessage:
          quotaMessage ?? 'Aksi menunggu konfirmasi. Anda dapat memilih Undo.',
    );
    notifyListeners();
    _undoTimer?.cancel();
    _undoTimer = Timer(policy.undoWindow, () => _releaseAfterUndo(mutation.id));
  }

  Future<void> undo() async {
    final mutationId = _state.pendingMutationId;
    if (mutationId == null || !_state.showUndo) return;
    _undoTimer?.cancel();
    await _outbox.cancel(mutationId);
    _state = _state.copyWith(
      paper: _state.paper.copyWith(status: PaperStatus.newPaper),
      clearPendingMutation: true,
      showUndo: false,
      statusMessage: 'Aksi dibatalkan.',
    );
    notifyListeners();
  }

  Future<void> _releaseAfterUndo(String mutationId) async {
    if (_state.pendingMutationId != mutationId || !_state.showUndo) return;
    try {
      await _outbox.release(mutationId);
    } on TriageSyncFailure catch (error) {
      _state = _state.copyWith(
        showUndo: false,
        statusMessage: '${error.message} Perubahan akan dicoba lagi.',
      );
      notifyListeners();
      return;
    }
    _state = _state.copyWith(
      clearPendingMutation: true,
      showUndo: false,
      statusMessage: _pendingLabel(),
    );
    notifyListeners();
  }

  int? _parseScore(String value) {
    if (!trainingHelpEnabled) return null;
    final score = int.tryParse(value.trim());
    if (score == null || score < 1 || score > 10) return null;
    return score;
  }

  PaperStatus _paperStatus(TriageAction action) {
    switch (action) {
      case TriageAction.accept:
        return PaperStatus.accepted;
      case TriageAction.reject:
        return PaperStatus.rejected;
      case TriageAction.defer:
        return PaperStatus.deferred;
    }
  }

  String _pendingLabel([String? prefix]) {
    final base = isOffline
        ? 'Offline - perubahan disimpan lokal.'
        : 'Menunggu sinkronisasi.';
    return prefix == null ? base : '$prefix $base';
  }

  @override
  void dispose() {
    _undoTimer?.cancel();
    super.dispose();
  }

  static String _defaultMutationId() =>
      'triage-${DateTime.now().microsecondsSinceEpoch}';
}
