/// Percakapan Studio dengan sumber terpilih, preview dan pemulihan command durable.
library;

import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import '../../core/api/api_models.dart';
import '../../core/api/json_codec.dart';
import '../../core/api/reader_asset_loader.dart';
import '../../core/api/request_ids.dart';
import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_overlays.dart';
import 'studio_arxiv_bar.dart';
import 'studio_draft_store.dart';
import 'studio_models.dart';
import 'studio_repository.dart';
import 'studio_view_model.dart';
import 'studio_name_dialog.dart';
import 'studio_sheet_format.dart';
import 'studio_sheet_report.dart';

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
    this.assetBaseUri,
    this.assetLoaderFactory,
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
  final Uri? assetBaseUri;
  final ReaderAssetLoader? Function(String roomId)? assetLoaderFactory;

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
  Future<void> _bindModel([StudioRoom? initialRoom]) async {
    final model = StudioViewModel(
      repository: widget.repository,
      store: _store,
      accountId: widget.accountId,
      roomId: _roomId,
      isAccountActive: widget.isAccountActive,
    );
    _model = model;
    model.addListener(_changed);
    if (initialRoom != null) {
      await model.initializeWithRoom(initialRoom);
    } else {
      await model.initialize();
    }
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
    final attachingOnly =
        _model?.command?.isActive == true && _model?.command?.kind == 'attach';
    final active =
        _creating ||
        _editingExamples ||
        _model?.submitting == true ||
        (_model?.command?.isActive == true && !attachingOnly);
    final canSend =
        !active &&
        _model?.hasUncertainSubmission != true &&
        (room == null ||
            room.capabilities['can_message'] == true ||
            attachingOnly);
    final usedExamples =
        (room?.examples.length ?? 0) + (_model?.pendingExamples.length ?? 0);
    return Scaffold(
      appBar: AppBar(
        title: Text(
          room?.specification?['name'] as String? ?? 'Format Studio',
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
            StudioArxivBar(
              examples: room?.examples ?? const [],
              pendingReferences: _model?.pendingExamples ?? const [],
              active: active,
              onAddExample: active || usedExamples >= 3 ? null : _pickExamples,
              onRemoveExample: active || attachingOnly
                  ? null
                  : (ref) => _removeExample(ref),
            ),
            if (_failure != null || _model?.error != null) _errorPanel(),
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
                  else if ((room?.messages.isEmpty ?? true) &&
                      _model?.pendingUserMessage == null &&
                      _model?.isAwaitingResponse != true)
                    _intro()
                  else
                    Builder(
                      builder: (context) {
                        final messages =
                            room?.messages ?? const <StudioMessage>[];
                        final pending = _model?.pendingUserMessage;
                        final awaiting = _model?.isAwaitingResponse == true;
                        final count =
                            messages.length +
                            (pending != null ? 1 : 0) +
                            (awaiting ? 1 : 0);

                        return ListView.builder(
                          controller: _scroll,
                          padding: const EdgeInsets.fromLTRB(16, 12, 16, 16),
                          itemCount: count,
                          itemBuilder: (context, index) {
                            if (index < messages.length) {
                              return _message(room!, messages[index]);
                            }
                            if (pending != null && index == messages.length) {
                              return _userBubble(pending, pending: true);
                            }
                            return _typingIndicator();
                          },
                        );
                      },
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
                  vertical: 4,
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
                  vertical: 4,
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
              padding: const EdgeInsets.fromLTRB(14, 4, 14, 12),
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 4),
                decoration: BoxDecoration(
                  color: context.appThemeTokens.surface,
                  borderRadius: BorderRadius.circular(24),
                  border: Border.all(color: context.appThemeTokens.borderSoft),
                  boxShadow: [
                    BoxShadow(
                      color: Colors.black.withValues(alpha: 0.03),
                      blurRadius: 8,
                      offset: const Offset(0, 2),
                    ),
                  ],
                ),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.end,
                  children: [
                    IconButton(
                      visualDensity: VisualDensity.compact,
                      tooltip: 'Add examples',
                      onPressed: active || usedExamples >= 3
                          ? null
                          : _pickExamples,
                      icon: Icon(
                        Icons.add,
                        size: 20,
                        color: context.appThemeTokens.ink2,
                      ),
                    ),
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
                          style: TextStyle(
                            fontSize: 13.5,
                            color: context.appThemeTokens.ink,
                          ),
                          decoration: InputDecoration(
                            hintText:
                                'Tulis instruksi atau bagian yang ingin diubah…',
                            hintStyle: TextStyle(
                              fontSize: 13,
                              color: context.appThemeTokens.ink2.withValues(
                                alpha: 0.7,
                              ),
                            ),
                            counterText: '',
                            border: InputBorder.none,
                            contentPadding: const EdgeInsets.symmetric(
                              vertical: 8,
                              horizontal: 4,
                            ),
                          ),
                          onChanged: _edit,
                        ),
                      ),
                    ),
                    const SizedBox(width: 4),
                    IconButton.filled(
                      visualDensity: VisualDensity.compact,
                      tooltip: 'Send message',
                      onPressed: canSend && _input.text.trim().isNotEmpty
                          ? _send
                          : null,
                      icon: const Icon(Icons.arrow_upward, size: 18),
                    ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
