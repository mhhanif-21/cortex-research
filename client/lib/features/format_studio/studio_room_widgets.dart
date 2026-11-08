/// Komponen chat yang memakai warna dan tipografi tema aktif.
part of 'studio_room_screen.dart';

extension _StudioRoomWidgets on _StudioRoomScreenState {
  /// Menjelaskan pembuatan format tanpa mengirim saran sebagai pesan otomatis.
  Widget _intro() => ListView(
    padding: const EdgeInsets.all(20),
    children: [
      Text(
        'Make research easier to read',
        style: Theme.of(context).textTheme.titleMedium,
      ),
      const SizedBox(height: 8),
      const Text(
        'Choose 1–3 arXiv examples, then describe what each section should explain. Try the format, give feedback, and save it when you are satisfied.',
      ),
      const SizedBox(height: 16),
      Wrap(
        spacing: 8,
        runSpacing: 8,
        children: [
          for (final prompt in [
            'Problem and solution',
            'Compare methods and evidence',
            'Explain results with tables and figures',
          ])
            ActionChip(
              label: ConstrainedBox(
                constraints: BoxConstraints(
                  maxWidth: MediaQuery.sizeOf(context).width - 96,
                ),
                child: Text(
                  prompt,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                ),
              ),
              onPressed: () {
                _input.text = prompt;
                _edit(prompt);
                _focus.requestFocus();
              },
            ),
        ],
      ),
    ],
  );

  /// Gelembung pesan pengguna dengan dukungan pratinjau optimistik.
  Widget _userBubble(String text, {bool pending = false, Key? key}) {
    final tokens = context.appThemeTokens;
    return Align(
      key: key,
      alignment: Alignment.centerRight,
      child: Container(
        constraints: const BoxConstraints(maxWidth: 560),
        margin: const EdgeInsets.only(top: 4, bottom: 4, left: 40),
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 11),
        decoration: BoxDecoration(
          color: pending
              ? tokens.surface2.withValues(alpha: 0.75)
              : tokens.surface2,
          border: Border.all(color: tokens.borderSoft),
          borderRadius: const BorderRadius.only(
            topLeft: Radius.circular(20),
            topRight: Radius.circular(20),
            bottomLeft: Radius.circular(20),
            bottomRight: Radius.circular(4),
          ),
        ),
        child: SelectableText(
          text,
          style: TextStyle(fontSize: 13.5, height: 1.45, color: tokens.ink),
        ),
      ),
    );
  }

  /// Avatar bulat asisten Cortex Guide pada percakapan Studio.
  Widget _assistantAvatar(Color primary) => Container(
    width: 28,
    height: 28,
    margin: const EdgeInsets.only(top: 2, right: 10),
    decoration: BoxDecoration(color: primary, shape: BoxShape.circle),
    alignment: Alignment.center,
    child: const Text(
      'C',
      style: TextStyle(
        color: Colors.white,
        fontWeight: FontWeight.bold,
        fontSize: 12,
      ),
    ),
  );

  /// Lencana tombol buka kartu artefak di dalam percakapan.
  Widget _openBadge(AppThemeTokens tokens, String label) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
    decoration: BoxDecoration(
      color: tokens.surface,
      border: Border.all(color: tokens.borderSoft),
      borderRadius: BorderRadius.circular(16),
    ),
    child: Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(
          label,
          style: TextStyle(
            fontSize: 11,
            fontWeight: FontWeight.w500,
            color: tokens.ink,
          ),
        ),
        const SizedBox(width: 2),
        Icon(Icons.north_east, size: 12, color: tokens.ink),
      ],
    ),
  );

  /// Kerangka gelembung asisten bersama untuk indikator proses maupun pesan selesai.
  Widget _assistantShell(
    Color primary,
    AppThemeTokens tokens,
    List<Widget> children, {
    Key? key,
  }) => Align(
    key: key,
    alignment: Alignment.centerLeft,
    child: Container(
      constraints: const BoxConstraints(maxWidth: 620),
      margin: const EdgeInsets.only(top: 6, bottom: 6, right: 32),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          _assistantAvatar(primary),
          Expanded(
            child: Container(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
              decoration: BoxDecoration(
                color: tokens.surface,
                border: Border.all(color: tokens.borderSoft),
                borderRadius: const BorderRadius.only(
                  topLeft: Radius.circular(4),
                  topRight: Radius.circular(20),
                  bottomLeft: Radius.circular(20),
                  bottomRight: Radius.circular(20),
                ),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: children,
              ),
            ),
          ),
        ],
      ),
    ),
  );

  /// Indikator pengetikan in-stream ala Claude atau ChatGPT saat AI merumuskan balasan.
  Widget _typingIndicator() {
    final tokens = context.appThemeTokens;
    final primary = Theme.of(context).colorScheme.primary;
    final room = _model?.room;
    final command = _model?.command;
    final isPreviewRunning = room?.state == 'preview_running';
    final statusTitle = isPreviewRunning
        ? 'Menyusun Example Report…'
        : command?.kind == 'summarize'
        ? 'Menyiapkan ringkasan aturan format…'
        : command?.kind == 'publish'
        ? 'Menyimpan Custom Format…'
        : 'Cortex Guide sedang merumuskan respons…';
    final statusSubtitle = isPreviewRunning
        ? 'Mengekstrak bukti paper arXiv, menulis bagian laporan, dan memvalidasi kutipan di background.'
        : null;

    return _assistantShell(primary, tokens, [
      Text(
        'Cortex Guide',
        style: TextStyle(
          fontSize: 11,
          fontWeight: FontWeight.w600,
          color: tokens.ink2,
        ),
      ),
      const SizedBox(height: 8),
      Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsets.only(top: 2),
            child: SizedBox(
              width: 14,
              height: 14,
              child: CircularProgressIndicator(
                strokeWidth: 2,
                color: tokens.sage,
              ),
            ),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  statusTitle,
                  style: TextStyle(
                    fontSize: 12.5,
                    fontWeight: isPreviewRunning
                        ? FontWeight.w600
                        : FontWeight.w400,
                    fontStyle: isPreviewRunning
                        ? FontStyle.normal
                        : FontStyle.italic,
                    color: isPreviewRunning ? tokens.ink : tokens.ink2,
                  ),
                ),
                if (statusSubtitle != null) ...[
                  const SizedBox(height: 3),
                  Text(
                    statusSubtitle,
                    style: TextStyle(
                      fontSize: 11.5,
                      height: 1.4,
                      color: tokens.ink2,
                    ),
                  ),
                ],
              ],
            ),
          ),
        ],
      ),
    ]);
  }

  /// Menampilkan status run terkait pesan tanpa metadata internal.
  Widget _message(StudioRoom room, StudioMessage message) {
    final user = message.role == 'user';
    final colors = Theme.of(context).colorScheme;
    final tokens = context.appThemeTokens;
    final primary = colors.primary;
    final sage = tokens.sage;
    Map<String, Object?>? run;
    for (final item in room.runs) {
      if (item['id'] == message.runId) run = item;
    }
    final old =
        message.runId != null && !room.previewRunIds.contains(message.runId);

    if (user) return _userBubble(message.text, key: ValueKey(message.id));

    return _assistantShell(primary, tokens, [
      Wrap(
        spacing: 8,
        runSpacing: 2,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          Text(
            'Cortex Guide',
            style: TextStyle(
              fontSize: 11,
              fontWeight: FontWeight.w600,
              color: tokens.ink2,
            ),
          ),
          if (run?['status'] == 'ready')
            Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(Icons.check, size: 12, color: sage),
                const SizedBox(width: 3),
                Text(
                  'Tervalidasi',
                  style: TextStyle(
                    fontSize: 10,
                    fontWeight: FontWeight.w600,
                    color: sage,
                  ),
                ),
              ],
            ),
        ],
      ),
      const SizedBox(height: 6),
      SelectableText(
        message.text,
        style: TextStyle(fontSize: 13.5, height: 1.45, color: tokens.ink),
      ),
      if (message.hasFormatSpace) _formatSpaceCard(room, message),
      if (message.hasExampleSpace)
        _exampleSpaceCard(room, message, run, old)
      else if (run != null && run['status'] == 'ready')
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: OutlinedButton.icon(
            onPressed: () => _openExampleSpace(room, message.runId),
            icon: const Icon(Icons.article_outlined, size: 16),
            label: Text(old ? 'Open previous example' : 'Open example'),
          ),
        ),
      if (run != null && run['status'] == 'failed_quality')
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Text(
            'This example needs revision. Describe what should change before trying again.',
            style: TextStyle(fontSize: 12, color: tokens.terracotta),
          ),
        ),
    ], key: ValueKey(message.id));
  }

  /// Ruang artefak draf format dalam percakapan dengan header dan tombol Buka.
  Widget _formatSpaceCard(StudioRoom room, StudioMessage message) {
    final spec = message.specificationSnapshot ?? room.specification;
    if (spec == null) return const SizedBox.shrink();
    final name = spec['name'] as String? ?? 'Format Rules';
    final sections = (spec['sections'] as List? ?? const [])
        .map(requireJsonObject)
        .toList();
    final version = message.specVersion ?? room.specVersion;
    final tokens = context.appThemeTokens;
    final primary = Theme.of(context).colorScheme.primary;

    return InkWell(
      borderRadius: BorderRadius.circular(12),
      onTap: () => _openFormatSpace(spec, version),
      child: Container(
        margin: const EdgeInsets.only(top: 10),
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: tokens.background,
          border: Border.all(color: tokens.borderSoft),
          borderRadius: BorderRadius.circular(12),
        ),
        child: Row(
          children: [
            Container(
              width: 36,
              height: 36,
              decoration: BoxDecoration(
                color: primary.withValues(alpha: 0.1),
                borderRadius: BorderRadius.circular(8),
              ),
              child: Icon(Icons.tune, size: 18, color: primary),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Flexible(
                        child: Text(
                          name,
                          style: TextStyle(
                            fontSize: 13,
                            fontWeight: FontWeight.w600,
                            color: tokens.ink,
                          ),
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                      const SizedBox(width: 6),
                      Container(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 5,
                          vertical: 1,
                        ),
                        decoration: BoxDecoration(
                          color: primary.withValues(alpha: 0.1),
                          borderRadius: BorderRadius.circular(4),
                        ),
                        child: Text(
                          'v$version',
                          style: TextStyle(
                            fontSize: 10,
                            fontWeight: FontWeight.w600,
                            color: primary,
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 2),
                  Text(
                    sections.isEmpty
                        ? 'Penjelasan & Aturan AI'
                        : '${sections.length} Bagian: ${sections.map((s) => s['title'] as String? ?? '').where((t) => t.isNotEmpty).join(' • ')}',
                    style: TextStyle(fontSize: 11, color: tokens.ink2),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                ],
              ),
            ),
            const SizedBox(width: 8),
            _openBadge(tokens, 'Buka'),
          ],
        ),
      ),
    );
  }

  /// Ruang artefak contoh laporan selesai dengan tombol Buka.
  Widget _exampleSpaceCard(
    StudioRoom room,
    StudioMessage message,
    Map<String, Object?>? run,
    bool old,
  ) {
    final tokens = context.appThemeTokens;
    final sage = tokens.sage;
    final paperId = run?['paper_id'] as String? ?? 'arXiv Paper';

    return InkWell(
      borderRadius: BorderRadius.circular(12),
      onTap: () => _openExampleSpace(room, message.runId),
      child: Container(
        margin: const EdgeInsets.only(top: 10),
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: tokens.background,
          border: Border.all(color: tokens.borderSoft),
          borderRadius: BorderRadius.circular(12),
        ),
        child: Row(
          children: [
            Container(
              width: 36,
              height: 36,
              decoration: BoxDecoration(
                color: sage.withValues(alpha: 0.12),
                borderRadius: BorderRadius.circular(8),
              ),
              child: Icon(Icons.menu_book, size: 18, color: sage),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Laporan Uji: $paperId',
                    style: TextStyle(
                      fontSize: 13,
                      fontWeight: FontWeight.w600,
                      color: tokens.ink,
                    ),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                  const SizedBox(height: 2),
                  Text(
                    'Contoh laporan • Siap ditelaah',
                    style: TextStyle(fontSize: 11, color: tokens.ink2),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                ],
              ),
            ),
            const SizedBox(width: 8),
            _openBadge(tokens, old ? 'Riwayat' : 'Buka'),
          ],
        ),
      ),
    );
  }

  /// Menyediakan pemulihan jeda tanpa membuat perkiraan waktu kuota.
  Widget _pausePanel(StudioRoom room, bool active) {
    final compact =
        MediaQuery.sizeOf(context).width < 360 ||
        MediaQuery.textScalerOf(context).scale(14) > 20 ||
        MediaQuery.viewInsetsOf(context).bottom > 0;
    final message = room.state == 'failed_provider'
        ? 'AI is unavailable. Your progress is saved.'
        : 'Paused. Your progress is saved; you can continue later.';
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
      child: Row(
        children: [
          Expanded(
            child: Tooltip(
              message: message,
              child: Text(
                compact ? 'Paused' : message,
                style: Theme.of(context).textTheme.bodySmall,
                maxLines: compact ? 1 : null,
                overflow: compact ? TextOverflow.ellipsis : null,
              ),
            ),
          ),
          if (room.capabilities['can_continue'] == true)
            TextButton(
              onPressed: active
                  ? null
                  : () => _model!.submit('continue', const {}),
              child: const Text('Continue'),
            ),
        ],
      ),
    );
  }

  /// Membedakan pengulangan intent yang sama dari pemuatan ulang percakapan.
  Widget _errorPanel() => MediaQuery.viewInsetsOf(context).bottom > 0
      ? TextButton.icon(
          onPressed: () => FocusManager.instance.primaryFocus?.unfocus(),
          icon: const Icon(Icons.info_outline),
          label: const Text('Review action issue'),
        )
      : Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                _failure ??
                    (_model?.error?.kind == ApiErrorKind.offline
                        ? 'Connection lost. Your text is kept.'
                        : 'The action could not be completed. Please try again.'),
              ),
              Wrap(
                spacing: 8,
                children: [
                  TextButton(
                    onPressed: _model == null
                        ? () {
                            _ensureRoom();
                          }
                        : _model!.refresh,
                    child: const Text('Refresh'),
                  ),
                  if (_model?.hasUncertainSubmission == true)
                    TextButton(
                      onPressed: _model!.submitting
                          ? null
                          : _model!.retrySubmission,
                      child: const Text('Retry action'),
                    ),
                  if (_model?.hasUncertainSubmission == true &&
                      _model!.canDiscardRejectedSubmission)
                    TextButton(
                      onPressed: _model!.discardRejectedSubmission,
                      child: const Text('Keep editing'),
                    ),
                ],
              ),
            ],
          ),
        );
}
