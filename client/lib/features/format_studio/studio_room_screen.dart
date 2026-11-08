/// Percakapan Studio dengan sumber terpilih, preview dan pemulihan command durable.
library;

import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import '../../core/api/api_models.dart';
import '../../core/api/json_codec.dart';
import '../../core/api/request_ids.dart';
import '../../core/ui/app_overlays.dart';
import 'studio_draft_store.dart';
import 'studio_models.dart';
import 'studio_repository.dart';
import 'studio_view_model.dart';
import 'studio_name_dialog.dart';
import 'format_space_screen.dart';

part 'studio_room_actions.dart';
part 'studio_room_widgets.dart';

/// Menyusun chat tanpa membuat room server sebelum tindakan pertama pengguna.
class StudioRoomScreen extends StatefulWidget {
  /// Menyuntikkan navigasi pemilihan sumber dan preview dari composition root.
  const StudioRoomScreen({
    super.key,
    required this.repository,
    required this.accountId,
    required this.isAccountActive,
    required this.onPickExamples,
    required this.onPreview,
    required this.onReview,
    this.roomId,
    this.draftStore,
  });
  final StudioRepository repository;
  final String accountId;
  final String? roomId;
  final bool Function() isAccountActive;
  final Future<List<String>?> Function(String roomId, int remaining)
  onPickExamples;
  final Future<void> Function(StudioRoom room, String runId) onPreview;
  final Future<bool> Function(StudioRoom room) onReview;
  final StudioDraftStore? draftStore;

  @override
  State<StudioRoomScreen> createState() => _StudioRoomScreenState();
}

class _StudioRoomScreenState extends State<StudioRoomScreen>
    with WidgetsBindingObserver {
  final _input = TextEditingController();
  final _scroll = ScrollController();
  final _focus = FocusNode();
  late final String _roomId;
  late final StudioDraftStore _store;
  StudioViewModel? _model;
  Future<void> _localWrites = Future.value();
  bool _creating = false;
  bool _editingExamples = false;
  bool _newMessages = false;
  bool _ready = false;
  bool _appForeground = true;
  String? _failure;
  int _messageCount = 0;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _roomId = widget.roomId ?? newCorrelationId();
    _store = widget.draftStore ?? StudioDraftStore();
    if (widget.roomId == null) {
      _restoreLocal();
    } else {
      _bindModel();
    }
  }

  /// Memulihkan teks lokal tanpa mengirim pesan atau membuat room kosong.
  Future<void> _restoreLocal() async {
    try {
      final saved = await _store.load(widget.accountId, _roomId);
      if (!mounted || !widget.isAccountActive()) return;
      if (_input.text.isEmpty) _input.text = saved.text;
    } on PlatformException {
      if (mounted) {
        setState(
          () =>
              _failure = 'Your draft could not be restored. Please try again.',
        );
      }
    } on FormatException {
      if (mounted) {
        setState(
          () => _failure =
              'Your saved draft could not be read. Your conversation is still available.',
        );
      }
    }
  }

  /// Mengikat pemulihan command pada scope akun dan room yang sama.
  Future<void> _bindModel() async {
    final model = StudioViewModel(
      repository: widget.repository,
      store: _store,
      accountId: widget.accountId,
      roomId: _roomId,
      isAccountActive: widget.isAccountActive,
    );
    _model = model;
    model.addListener(_changed);
    await model.initialize();
    if (!mounted || !widget.isAccountActive()) return;
    if (widget.roomId == null) {
      await model.edit(_input.text);
    } else {
      _input.text = model.draft;
    }
    if (mounted) setState(() => _ready = true);
  }

  /// Mengikuti pesan baru hanya ketika pengguna sedang berada dekat akhir chat.
  void _changed() {
    if (!mounted || !widget.isAccountActive()) return;
    final nearEnd = !_scroll.hasClients || _scroll.position.extentAfter < 96;
    final count = _model?.room?.messages.length ?? 0;
    final added = count > _messageCount;
    _messageCount = count;
    if (_ready && _input.text != _model!.draft) _input.text = _model!.draft;
    setState(() {
      if (added && !nearEnd) _newMessages = true;
    });
    if (added && nearEnd) _goToEnd();
  }

  /// Menggulir sesudah layout tanpa membangun seluruh riwayat chat sekaligus.
  void _goToEnd() => WidgetsBinding.instance.addPostFrameCallback((_) {
    if (!mounted || !_scroll.hasClients) return;
    _scroll.animateTo(
      _scroll.position.maxScrollExtent,
      duration: const Duration(milliseconds: 180),
      curve: Curves.easeOut,
    );
    if (_newMessages) setState(() => _newMessages = false);
  });

  /// Menghentikan polling saat layar tidak berada di foreground aplikasi.
  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    _appForeground = state == AppLifecycleState.resumed;
    _model?.setForeground(_appForeground);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _model?.removeListener(_changed);
    _model?.dispose();
    _input.dispose();
    _scroll.dispose();
    _focus.dispose();
    super.dispose();
  }

  /// Menyediakan perubahan state untuk bagian aksi dalam library yang sama.
  void _update(VoidCallback action) => setState(action);

  @override
  Widget build(BuildContext context) {
    final room = _model?.room;
    final active =
        _creating ||
        _editingExamples ||
        _model?.submitting == true ||
        _model?.command?.isActive == true;
    final canSend =
        !active &&
        _model?.hasUncertainSubmission != true &&
        (room == null || room.capabilities['can_message'] == true);
    return Scaffold(
      appBar: AppBar(
        title: Text(
          room?.specification?['name'] as String? ?? 'Create a format',
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
        ),
        actions: [
          if (room?.specification != null)
            IconButton(
              tooltip: 'Format name',
              onPressed: active ? null : _rename,
              icon: const Icon(Icons.edit_outlined),
            ),
        ],
      ),
      body: SafeArea(
        child: Column(
          children: [
            _examples(room, active),
            if (_failure != null || _model?.error != null) _errorPanel(),
            if (_model?.command?.isActive == true || _creating)
              const LinearProgressIndicator(),
            if (room != null &&
                {
                  'paused_quota',
                  'paused_provider',
                  'failed_provider',
                }.contains(room.state))
              _pausePanel(room, active),
            Expanded(
              child: Stack(
                children: [
                  if (!_ready && widget.roomId != null)
                    const Center(child: CircularProgressIndicator())
                  else if (room == null || room.messages.isEmpty)
                    _intro()
                  else
                    ListView.builder(
                      controller: _scroll,
                      padding: const EdgeInsets.fromLTRB(16, 12, 16, 16),
                      itemCount: room.messages.length,
                      itemBuilder: (context, index) =>
                          _message(room, room.messages[index]),
                    ),
                  if (_newMessages)
                    Align(
                      alignment: Alignment.bottomCenter,
                      child: Padding(
                        padding: const EdgeInsets.all(12),
                        child: FilledButton.tonalIcon(
                          onPressed: _goToEnd,
                          icon: const Icon(Icons.arrow_downward),
                          label: const Text('New messages'),
                        ),
                      ),
                    ),
                ],
              ),
            ),
            if (room != null &&
                room.summary == null &&
                room.capabilities['can_summarize'] == true)
              Padding(
                padding: const EdgeInsets.symmetric(
                  horizontal: 16,
                  vertical: 6,
                ),
                child: SizedBox(
                  width: double.infinity,
                  child: OutlinedButton(
                    onPressed: active
                        ? null
                        : () => _model!.submit('summary', const {}),
                    child: const Text('Review format rules'),
                  ),
                ),
              ),
            if (room?.summary != null && room?.state == 'awaiting_confirmation')
              Padding(
                padding: const EdgeInsets.symmetric(
                  horizontal: 16,
                  vertical: 6,
                ),
                child: SizedBox(
                  width: double.infinity,
                  child: FilledButton.tonal(
                    onPressed: active ? null : _review,
                    child: const Text('Review and save format'),
                  ),
                ),
              ),
            if (room?.state == 'published')
              const Padding(
                padding: EdgeInsets.all(8),
                child: Text(
                  'Format saved. You can now choose it when creating a report.',
                ),
              ),
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 6, 12, 12),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: [
                  Expanded(
                    child: CallbackShortcuts(
                      bindings: {
                        const SingleActivator(
                          LogicalKeyboardKey.enter,
                          control: true,
                        ): () {
                          if (canSend) _send();
                        },
                      },
                      child: TextField(
                        controller: _input,
                        focusNode: _focus,
                        minLines: 1,
                        maxLines: MediaQuery.viewInsetsOf(context).bottom > 0
                            ? 2
                            : 5,
                        maxLength: 6000,
                        keyboardType: TextInputType.multiline,
                        textInputAction: TextInputAction.newline,
                        decoration: const InputDecoration(
                          hintText: 'Describe the format or give feedback…',
                          counterText: '',
                        ),
                        onChanged: _edit,
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  IconButton.filled(
                    tooltip: 'Send message',
                    onPressed: canSend && _input.text.trim().isNotEmpty
                        ? _send
                        : null,
                    icon: const Icon(Icons.arrow_upward),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
