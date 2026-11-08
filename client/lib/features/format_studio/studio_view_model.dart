/// Pengendali room dengan polling terarah dan retry intent yang tidak mengganda.
library;

import 'dart:async';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import '../../core/api/api_models.dart';
import '../../core/api/request_ids.dart';
import 'studio_draft_store.dart';
import 'studio_models.dart';
import 'studio_repository.dart';

/// Memisahkan editor lokal, command server dan snapshot room yang telah tersimpan.
class StudioViewModel extends ChangeNotifier {
  /// Mengikat satu scope akun dan menyediakan pagar respons akun yang sudah berubah.
  StudioViewModel({
    required this.repository,
    required this.store,
    required this.accountId,
    required this.roomId,
    required this.isAccountActive,
    this.pollInterval = const Duration(milliseconds: 500),
  });

  final StudioRepository repository;
  final StudioDraftStore store;
  final String accountId;
  final String roomId;
  final bool Function() isAccountActive;
  final Duration pollInterval;
  final List<String> pendingExamples = <String>[];
  StudioRoom? room;
  StudioCommand? command;
  ApiError? error;
  String draft = '';
  Map<String, Object?>? _outbox;
  Timer? _timer;
  bool _disposed = false;
  bool _foreground = true;
  bool loading = false;
  bool submitting = false;
  String? _submittingAction;
  String? _queuedChatText;
  Future<void> _writes = Future.value();
  String? _optimisticUserMessage;
  bool get _active => !_disposed && isAccountActive();
  bool get hasUncertainSubmission => _outbox != null;
  bool get canDiscardRejectedSubmission => _outbox?['rejected'] == true;
  bool get isAttachingExamples =>
      pendingExamples.isNotEmpty ||
      (command?.isActive == true && command?.kind == 'attach') ||
      _submittingAction == 'examples';

  /// Pesan yang sedang dikirim dan menunggu penerimaan dari server.
  String? get pendingUserMessage {
    if (_optimisticUserMessage != null) return _optimisticUserMessage;
    if (_queuedChatText != null) return _queuedChatText;
    if (_outbox != null && _outbox!['action'] == 'messages') {
      final payload = _outbox!['payload'];
      if (payload is Map && payload['text'] is String) {
        return payload['text'] as String;
      }
    }
    return null;
  }

  /// Menandakan apakah sistem sedang memproses pesan atau menunggu balasan asisten.
  bool get isAwaitingResponse =>
      (command?.isActive == true && command?.kind != 'attach') ||
      (submitting && _submittingAction != 'examples') ||
      hasUncertainSubmission ||
      _optimisticUserMessage != null ||
      _queuedChatText != null;

  /// Pesan draf format paling mutakhir yang tersedia pada riwayat obrolan.
  StudioMessage? get latestFormatDraftMessage {
    final msgs = room?.messages;
    if (msgs == null) return null;
    for (var i = msgs.length - 1; i >= 0; i--) {
      if (msgs[i].hasFormatSpace) return msgs[i];
    }
    return null;
  }

  /// Pesan contoh laporan paling mutakhir yang selesai dan siap dibaca.
  StudioMessage? get latestExampleReportMessage {
    final msgs = room?.messages;
    if (msgs == null) return null;
    for (var i = msgs.length - 1; i >= 0; i--) {
      if (msgs[i].hasExampleSpace) return msgs[i];
    }
    return null;
  }

  /// Memeriksa ketersediaan ruang artefak format draf.
  bool get hasFormatSpace => latestFormatDraftMessage != null;

  /// Memeriksa ketersediaan ruang artefak contoh laporan.
  bool get hasExampleSpace => latestExampleReportMessage != null;

  /// Memuat editor dengan snapshot room awal yang baru dibuat tanpa GET tambahan.
  Future<void> initializeWithRoom(StudioRoom initialRoom) async {
    room = initialRoom;
    try {
      final saved = await store.load(accountId, roomId);
      if (!_active) return;
      draft = saved.text;
      _outbox = saved.outbox;
      notifyListeners();
    } on FormatException {
      if (!_active) return;
      error = ApiError.fromStatusCode(422);
      notifyListeners();
    } on PlatformException {
      if (!_active) return;
      error = ApiError.fromStatusCode(500);
      notifyListeners();
    }
  }

  /// Mengantrekan referensi paper arXiv agar diproses di background tanpa menahan chat.
  void enqueueExamples(Iterable<String> references) {
    if (!_active || room == null) return;
    for (final raw in references) {
      final ref = raw.trim();
      if (ref.isEmpty) continue;
      final base = ref.split('v').first;
      final alreadyAttached = room!.examples.any((item) {
        final existing = item['reference'] as String? ?? '';
        return existing == ref || existing.split('v').first == base;
      });
      if (!alreadyAttached && !pendingExamples.contains(ref)) {
        pendingExamples.add(ref);
      }
    }
    notifyListeners();
    unawaited(_drainQueues());
  }

  /// Menjalankan antrean chat tertunda lebih dulu sebelum melanjutkan antrean contoh paper.
  Future<void> _drainQueues() async {
    if (!_active ||
        submitting ||
        _outbox != null ||
        room == null ||
        command?.isActive == true ||
        error != null) {
      return;
    }
    if (_queuedChatText != null) {
      final text = _queuedChatText!;
      _queuedChatText = null;
      await submit('messages', {'text': text});
      return;
    }
    if (pendingExamples.isNotEmpty && room!.examples.length < 3) {
      final nextRef = pendingExamples.first;
      await submit('examples', {'reference': nextRef});
    } else if (room!.examples.length >= 3 && pendingExamples.isNotEmpty) {
      pendingExamples.clear();
      notifyListeners();
    }
  }

  /// Memuat editor tanpa mengirimkannya dan menemukan pekerjaan yang masih berjalan.
  Future<void> initialize() async {
    try {
      final saved = await store.load(accountId, roomId);
      if (!_active) return;
      draft = saved.text;
      _outbox = saved.outbox;
      await refresh();
    } on FormatException {
      if (!_active) return;
      error = ApiError.fromStatusCode(422);
      notifyListeners();
      await refresh();
    } on PlatformException {
      if (!_active) return;
      error = ApiError.fromStatusCode(500);
      notifyListeners();
    }
  }

  /// Menyimpan perubahan editor secara berurutan sehingga penulisan lama tidak menang.
  Future<void> edit(String text) async {
    if (!_active || text.length > 6000) return;
    draft = text;
    try {
      await _save();
    } on PlatformException {
      if (!_active) return;
      error = ApiError.fromStatusCode(500);
      notifyListeners();
    }
  }

  /// Mengurutkan snapshot durable tanpa menyimpan bearer atau dokumen preview.
  Future<void> _save() {
    final snapshot = StudioDraft(text: draft, outbox: _outbox);
    final write = _writes
        .catchError((Object _) {})
        .then((_) => store.save(accountId, roomId, snapshot));
    _writes = write;
    return write;
  }

  /// Memuat room dan mematikan status lama segera setelah command selesai.
  Future<void> refresh() async {
    if (!_active || loading) return;
    loading = true;
    final result = await repository.room(roomId);
    if (!_active) return;
    error = result.error;
    if (result.isSuccess) {
      room = result.value;
      pendingExamples.removeWhere((pending) {
        final base = pending.split('v').first;
        return room!.examples.any((item) {
          final existing = item['reference'] as String? ?? '';
          return existing == pending || existing.split('v').first == base;
        });
      });
      if (_optimisticUserMessage != null &&
          room!.messages.any(
            (m) => m.role == 'user' && m.text == _optimisticUserMessage,
          )) {
        _optimisticUserMessage = null;
      }
      final previous = command;
      command = room!.activeCommand ?? previous;
      if (room!.activeCommand == null && previous?.isActive == true) {
        final finished = await repository.command(previous!.id);
        if (!_active) return;
        if (finished.isSuccess) {
          command = finished.value;
          if (command!.status == 'failed') error = ApiError.fromStatusCode(500);
        } else {
          error = finished.error;
        }
        if (previous.kind == 'attach' && pendingExamples.isNotEmpty) {
          pendingExamples.removeAt(0);
        }
      }
      if (error != null || command?.status == 'failed') {
        if (command?.kind != 'attach') {
          _optimisticUserMessage = null;
          _queuedChatText = null;
        }
      }
    }
    loading = false;
    notifyListeners();
    _schedule();
    if (_active &&
        command?.isActive != true &&
        error == null &&
        (_queuedChatText != null || pendingExamples.isNotEmpty)) {
      unawaited(_drainQueues());
    }
  }

  /// Mengirim teks hanya setelah intent disimpan dan mencegah ketukan ganda.
  Future<void> send() async {
    final text = draft.trim();
    if (!_active ||
        submitting ||
        hasUncertainSubmission ||
        room == null ||
        text.isEmpty) {
      return;
    }
    if (command?.isActive == true) {
      if (command?.kind == 'attach') {
        _queuedChatText = text;
        _optimisticUserMessage = text;
        draft = '';
        notifyListeners();
        await _save();
      }
      return;
    }
    await submit('messages', {'text': text});
  }

  /// Menyimpan request ID sebelum jaringan sehingga timeout aman untuk diulang.
  Future<void> submit(String action, Map<String, Object?> payload) async {
    if (!_active ||
        submitting ||
        _outbox != null ||
        room == null ||
        command?.isActive == true) {
      return;
    }
    submitting = true;
    _submittingAction = action;
    if (action == 'messages' && payload['text'] is String) {
      _optimisticUserMessage = payload['text'] as String;
    }
    _outbox = {
      'request_id': newCorrelationId(),
      'expected_version': room!.version,
      'action': action,
      'payload': payload,
    };
    notifyListeners();
    try {
      await _save();
      if (!_active) return;
      await _sendOutbox();
    } on PlatformException {
      if (_active) {
        error = ApiError.fromStatusCode(500);
        _optimisticUserMessage = null;
      }
    } finally {
      submitting = false;
      _submittingAction = null;
      if (_active) notifyListeners();
    }
  }

  /// Mengulang envelope yang sama hanya setelah pengguna meminta retry.
  Future<void> retrySubmission() async {
    if (!_active || submitting || _outbox == null) return;
    submitting = true;
    try {
      await _sendOutbox();
    } on PlatformException {
      if (_active) error = ApiError.fromStatusCode(500);
    } finally {
      submitting = false;
      if (_active) notifyListeners();
    }
  }

  /// Membuka editor kembali hanya setelah server secara pasti menolak intent.
  Future<void> discardRejectedSubmission() async {
    if (!_active ||
        submitting ||
        _outbox == null ||
        !canDiscardRejectedSubmission) {
      return;
    }
    _outbox = null;
    await _save();
    if (_active) await refresh();
  }

  /// Menerapkan hasil acceptance tanpa menganggap command telah selesai.
  Future<void> _sendOutbox() async {
    final intent = _outbox!;
    final payload = Map<String, Object?>.from(intent['payload'] as Map);
    final result = await repository.submit(
      roomId: roomId,
      requestId: intent['request_id'] as String,
      expectedVersion: intent['expected_version'] as int,
      action: intent['action'] as String,
      payload: payload,
    );
    if (!_active) return;
    error = result.error;
    if (!result.isSuccess &&
        {
          ApiErrorKind.validation,
          ApiErrorKind.conflict,
        }.contains(error?.kind)) {
      _outbox = {...intent, 'rejected': true};
      await _save();
      if (!_active) return;
    }
    if (result.isSuccess) {
      command = result.value;
      if (intent['action'] == 'messages' && draft.trim() == payload['text']) {
        draft = '';
      }
      _outbox = null;
      await _save();
      if (!_active) return;
      await refresh();
    }
    notifyListeners();
    _schedule();
  }

  /// Menghentikan timer di background dan menyegarkan state saat aplikasi kembali.
  void setForeground(bool value) {
    _foreground = value;
    _timer?.cancel();
    if (value && _active) unawaited(refresh());
  }

  /// Menjalankan satu timer hanya untuk command aktif pada room yang terlihat.
  void _schedule() {
    _timer?.cancel();
    if (_active && _foreground && command?.isActive == true && error == null) {
      _timer = Timer(pollInterval, refresh);
    }
  }

  /// Membuang timer dan menolak hasil request yang tiba setelah layar ditutup.
  @override
  void dispose() {
    _disposed = true;
    _timer?.cancel();
    super.dispose();
  }
}
