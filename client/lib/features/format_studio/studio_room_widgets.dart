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

  /// Menampilkan contoh aktif dan menyediakan penghapusan eksplisit.
  Widget _examples(StudioRoom? room, bool active) {
    final compact =
        MediaQuery.sizeOf(context).width < 360 ||
        MediaQuery.textScalerOf(context).scale(14) > 20;
    final add = active || (room?.examples.length ?? 0) >= 3
        ? null
        : _pickExamples;
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.fromLTRB(16, 6, 16, 8),
      decoration: BoxDecoration(
        border: Border(
          bottom: BorderSide(color: Theme.of(context).dividerColor),
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  'Examples (${room?.examples.length ?? 0}/3)',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: Theme.of(context).textTheme.labelLarge,
                ),
              ),
              if (compact)
                IconButton.filledTonal(
                  tooltip: 'Add examples',
                  onPressed: add,
                  icon: const Icon(Icons.add),
                )
              else
                TextButton.icon(
                  onPressed: add,
                  icon: const Icon(Icons.add, size: 18),
                  label: const Text('Add examples'),
                ),
            ],
          ),
          if (room != null &&
              room.examples.isNotEmpty &&
              MediaQuery.viewInsetsOf(context).bottom == 0)
            SizedBox(
              height: 94,
              child: ListView.separated(
                scrollDirection: Axis.horizontal,
                itemCount: room.examples.length,
                separatorBuilder: (_, _) => const SizedBox(width: 8),
                itemBuilder: (context, index) {
                  final example = room.examples[index];
                  return SizedBox(
                    width: 240,
                    child: Card(
                      child: Padding(
                        padding: const EdgeInsets.only(left: 10),
                        child: Row(
                          children: [
                            Expanded(
                              child: Text(
                                example['title'] as String? ??
                                    example['reference'] as String,
                                maxLines: 2,
                                overflow: TextOverflow.ellipsis,
                              ),
                            ),
                            IconButton(
                              tooltip: 'Remove example',
                              onPressed: active
                                  ? null
                                  : () => _removeExample(
                                      example['reference'] as String,
                                    ),
                              icon: const Icon(Icons.close, size: 18),
                            ),
                          ],
                        ),
                      ),
                    ),
                  );
                },
              ),
            ),
        ],
      ),
    );
  }

  /// Menampilkan status run terkait pesan tanpa metadata internal.
  Widget _message(StudioRoom room, StudioMessage message) {
    final user = message.role == 'user';
    final colors = Theme.of(context).colorScheme;
    Map<String, Object?>? run;
    for (final item in room.runs) {
      if (item['id'] == message.runId) run = item;
    }
    final old =
        message.runId != null && !room.previewRunIds.contains(message.runId);
    return Align(
      key: ValueKey(message.id),
      alignment: user ? Alignment.centerRight : Alignment.centerLeft,
      child: Container(
        constraints: const BoxConstraints(maxWidth: 620),
        margin: EdgeInsets.only(
          top: 6,
          bottom: 6,
          left: user ? 28 : 0,
          right: user ? 0 : 28,
        ),
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: user ? colors.primaryContainer : colors.surfaceContainerLow,
          borderRadius: BorderRadius.circular(14),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SelectableText(
              message.text,
              style: Theme.of(context).textTheme.bodyMedium,
            ),
            if (message.hasFormatSpace) _formatSpaceCard(room, message),
            if (message.hasExampleSpace)
              _exampleSpaceCard(room, message, run, old)
            else if (run != null && run['status'] == 'ready')
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: OutlinedButton.icon(
                  onPressed: () => _preview(room, message.runId!),
                  icon: const Icon(Icons.article_outlined, size: 18),
                  label: Text(old ? 'Open previous example' : 'Open example'),
                ),
              ),
            if (run != null && run['status'] == 'failed_quality')
              const Padding(
                padding: EdgeInsets.only(top: 8),
                child: Text(
                  'This example needs revision. Describe what should change before trying again.',
                ),
              ),
          ],
        ),
      ),
    );
  }

  /// Ruang artefak draf format dalam percakapan dengan header dan tombol Open.
  Widget _formatSpaceCard(StudioRoom room, StudioMessage message) {
    final spec = message.specificationSnapshot!;
    final name = spec['name'] as String? ?? 'Format Rules';
    final sections = (spec['sections'] as List? ?? const [])
        .map(requireJsonObject)
        .toList();
    final version = message.specVersion ?? room.specVersion;
    final colors = Theme.of(context).colorScheme;

    return Container(
      margin: const EdgeInsets.only(top: 10),
      decoration: BoxDecoration(
        color: colors.surfaceContainerHighest.withValues(alpha: 0.5),
        border: Border.all(color: colors.outlineVariant),
        borderRadius: BorderRadius.circular(10),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
            decoration: BoxDecoration(
              color: colors.surfaceContainerHighest,
              borderRadius: const BorderRadius.vertical(
                top: Radius.circular(9),
              ),
            ),
            child: Row(
              children: [
                const Icon(Icons.dashboard_customize_outlined, size: 18),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    '$name (v$version)',
                    style: Theme.of(context).textTheme.labelLarge,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
                TextButton.icon(
                  onPressed: () => _openFormatSpace(spec, version),
                  icon: const Icon(Icons.open_in_full, size: 14),
                  label: const Text('Open'),
                ),
              ],
            ),
          ),
          Padding(
            padding: const EdgeInsets.all(12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                for (final section in sections) ...[
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          section['title'] as String? ?? '',
                          style: Theme.of(context).textTheme.titleSmall,
                        ),
                      ),
                      if (message.updatedSections.contains(section['id']))
                        Container(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 6,
                            vertical: 2,
                          ),
                          decoration: BoxDecoration(
                            color: colors.primaryContainer,
                            borderRadius: BorderRadius.circular(4),
                          ),
                          child: Text(
                            'Updated',
                            style: Theme.of(context).textTheme.labelSmall
                                ?.copyWith(color: colors.onPrimaryContainer),
                          ),
                        ),
                    ],
                  ),
                  const SizedBox(height: 2),
                  Text(
                    section['description'] as String? ??
                        section['instructions'] as String? ??
                        '',
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                  const SizedBox(height: 6),
                ],
              ],
            ),
          ),
        ],
      ),
    );
  }

  /// Ruang artefak contoh laporan selesai dengan tombol Open pembaca.
  Widget _exampleSpaceCard(
    StudioRoom room,
    StudioMessage message,
    Map<String, Object?>? run,
    bool old,
  ) {
    final colors = Theme.of(context).colorScheme;
    final paperId = run?['paper_id'] as String? ?? 'arXiv Paper';
    return Container(
      margin: const EdgeInsets.only(top: 10),
      decoration: BoxDecoration(
        color: colors.surfaceContainerHighest.withValues(alpha: 0.5),
        border: Border.all(color: colors.outlineVariant),
        borderRadius: BorderRadius.circular(10),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
            decoration: BoxDecoration(
              color: colors.surfaceContainerHighest,
              borderRadius: const BorderRadius.vertical(
                top: Radius.circular(9),
              ),
            ),
            child: Row(
              children: [
                const Icon(Icons.article_outlined, size: 18),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    'Example Report ($paperId)',
                    style: Theme.of(context).textTheme.labelLarge,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
                TextButton.icon(
                  onPressed: () => _preview(room, message.runId!),
                  icon: const Icon(Icons.open_in_new, size: 14),
                  label: Text(old ? 'Open previous' : 'Open'),
                ),
              ],
            ),
          ),
          Padding(
            padding: const EdgeInsets.all(12),
            child: Row(
              children: [
                Icon(
                  Icons.check_circle_outline,
                  size: 16,
                  color: colors.primary,
                ),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    'Example generated and ready to read in full reader.',
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                ),
              ],
            ),
          ),
        ],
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
