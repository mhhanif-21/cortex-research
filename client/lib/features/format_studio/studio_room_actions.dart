/// Aksi chat yang menjaga input, versi room dan identitas retry pengguna.
part of 'studio_room_screen.dart';

extension _StudioRoomActions on _StudioRoomScreenState {
  /// Menyimpan editor secara berurutan sebelum ada tindakan pengiriman.
  void _edit(String text) {
    _update(() {});
    final model = _model;
    if (model != null) {
      unawaited(model.edit(text));
      return;
    }
    final snapshot = StudioDraft(text: text);
    _localWrites = _localWrites
        .catchError((Object _) {})
        .then((_) => _store.save(widget.accountId, _roomId, snapshot))
        .catchError((Object _) {
          if (mounted) {
            _update(
              () => _failure = 'Your draft could not be saved on this device.',
            );
          }
        });
  }

  /// Membuat room hanya setelah pengguna mengirim pesan atau memilih sumber.
  Future<bool> _ensureRoom() async {
    if (_model != null) return _model!.room != null;
    if (_creating) return false;
    _update(() {
      _creating = true;
      _failure = null;
    });
    await _localWrites;
    final result = await widget.repository.create(_roomId);
    if (!mounted || !widget.isAccountActive()) return false;
    if (!result.isSuccess) {
      _update(() {
        _creating = false;
        _failure =
            'The conversation could not be opened. Your text is kept; try again.';
      });
      return false;
    }
    await _bindModel();
    if (!mounted) return false;
    _update(() => _creating = false);
    return _model?.room != null;
  }

  /// Mengirim pesan sebagai intent durable dan mempertahankan editor yang sedang diperbarui.
  Future<void> _send() async {
    if (_input.text.trim().isEmpty || !await _ensureRoom() || !mounted) return;
    await _model!.edit(_input.text);
    await _model!.send();
    if (mounted) _goToEnd();
  }

  /// Membuka picker terisolasi lalu mengantre acquisition contoh secara berurutan.
  Future<void> _pickExamples() async {
    if (!await _ensureRoom() || !mounted) return;
    final model = _model!;
    final remaining = 3 - model.room!.examples.length;
    if (remaining <= 0) return;
    model.setForeground(false);
    final references = await widget.onPickExamples(_roomId, remaining);
    if (!mounted || !widget.isAccountActive()) return;
    if (references != null && references.isNotEmpty) {
      _update(() {
        _editingExamples = true;
        _failure = null;
      });
      for (final reference in references.take(remaining)) {
        await model.submit('examples', {'reference': reference});
        while (mounted &&
            _appForeground &&
            widget.isAccountActive() &&
            model.command?.isActive == true &&
            model.error == null) {
          await Future<void>.delayed(model.pollInterval);
          if (!mounted || !widget.isAccountActive()) return;
          await model.refresh();
        }
        if (!mounted || !widget.isAccountActive()) return;
        if (model.error != null ||
            !model.room!.examples.any(
              (item) => item['reference'] == reference,
            )) {
          _update(
            () => _failure =
                'Some examples could not be added. Check your examples before trying again.',
          );
          break;
        }
      }
      if (mounted) _update(() => _editingExamples = false);
    }
    model.setForeground(_appForeground);
  }

  /// Menghapus pilihan setelah konfirmasi tanpa menghapus sumber historis.
  Future<void> _removeExample(String reference) async {
    final model = _model!;
    final confirmed = await showAppConfirmDialog(
      context,
      title: 'Remove example?',
      message:
          'Previous previews stay in the conversation. Review new examples before saving the format.',
      confirmLabel: 'Remove',
    );
    if (!confirmed || !mounted) return;
    _update(() => _editingExamples = true);
    final result = await widget.repository.removeExample(
      _roomId,
      reference,
      model.room!.version,
    );
    if (!mounted) return;
    _update(() {
      _editingExamples = false;
      _failure = result.isSuccess
          ? null
          : 'The example could not be removed. Refresh and try again.';
    });
    await model.refresh();
  }

  /// Membuka preview nyata dan menghentikan polling layar yang tertutup.
  Future<void> _preview(StudioRoom room, String runId) async {
    _model!.setForeground(false);
    await widget.onPreview(room, runId);
    if (mounted) {
      _model!.setForeground(_appForeground);
      _focus.requestFocus();
    }
  }

  /// Membuka lembar artefak Format Space untuk memeriksa aturan format.
  void _openFormatSpace(Map<String, Object?> spec, [int? version]) {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.transparent,
      builder: (_) => FractionallySizedBox(
        heightFactor: 0.92,
        child: StudioSheetFormat(
          specification: spec,
          specVersion: version,
          onAskRevision: (contextName) {
            _input.text = 'Ubah pada [$contextName]: ';
            _edit(_input.text);
            _focus.requestFocus();
          },
          onSaveFormat: _review,
        ),
      ),
    );
  }

  /// Membuka lembar artefak Example Report untuk menelaah contoh laporan.
  void _openExampleSpace(StudioRoom room, [String? runId]) {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.transparent,
      builder: (_) => FractionallySizedBox(
        heightFactor: 0.92,
        child: StudioSheetReport(
          runs: room.runs,
          initialRunId: runId,
          repository: widget.repository,
          roomId: _roomId,
          onAskRevision: (contextName) {
            _input.text = 'Ubah pada [$contextName]: ';
            _edit(_input.text);
            _focus.requestFocus();
          },
          onSaveFormat: _review,
          onOpenFullReader: (id) => _preview(room, id),
        ),
      ),
    );
  }

  /// Meminta persetujuan ringkasan secara eksplisit dan mempertahankan konteks pemanggil.
  Future<void> _review() async {
    final model = _model!;
    model.setForeground(false);
    final saved = await widget.onReview(model.room!);
    if (!mounted) return;
    model.setForeground(_appForeground);
    if (saved) Navigator.of(context).pop(_roomId);
  }

  /// Mengganti nama tanpa memanggil model atau mengulang isi laporan.
  Future<void> _rename() async {
    await showStudioNameDialog(
      context,
      name: _model!.room!.specification?['name'] as String? ?? '',
      onSave: (name) async {
        final result = await widget.repository.rename(
          _roomId,
          name,
          _model!.room!.version,
        );
        await _model!.refresh();
        if (!result.isSuccess) throw StateError('Name was not saved');
      },
    );
  }
}
