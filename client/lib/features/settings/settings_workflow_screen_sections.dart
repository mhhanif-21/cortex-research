// Part of settings_workflow_screen: pembangun bagian antarmuka pengaturan.

part of 'settings_workflow_screen.dart';

extension _SettingsSections on _CoreSettingsWorkflowScreenState {
  Widget _goalSection(SettingsWorkflowData data) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        _sectionTitle('Tujuan riset'),
        _textField(_goal, 'Tujuan riset saat ini', 'settings-goal'),
        const SizedBox(height: 8),
        FilledButton.tonal(
          key: const ValueKey('settings-save-goal'),
          onPressed: _saving
              ? null
              : () => _mutate(() => widget.repository.replaceGoal(_goal.text)),
          child: const Text('Simpan tujuan riset'),
        ),
      ],
    );
  }

  Widget _categoriesSection(SettingsWorkflowData data) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        _sectionTitle('Kategori'),
        _textField(_categoryName, 'Nama kategori baru', 'settings-category-name'),
        const SizedBox(height: 8),
        _textField(
          _categoryDescription,
          'Deskripsi (opsional)',
          'settings-category-description',
        ),
        const SizedBox(height: 8),
        FilledButton.tonal(
          key: const ValueKey('settings-create-category'),
          onPressed: _saving ? null : _createCategory,
          child: const Text('Tambah kategori'),
        ),
        const SizedBox(height: 12),
        if (data.configuration.categories.isEmpty)
          const Text('Belum ada kategori.')
        else
          ...data.configuration.categories.map(
            (category) => ListTile(
              key: ValueKey('settings-category-${category.id}'),
              contentPadding: EdgeInsets.zero,
              title: Text(category.name),
              subtitle: Text(
                category.archived
                    ? 'Diarsipkan'
                    : category.isLocked
                    ? 'Dikunci'
                    : (category.description ?? 'Tanpa deskripsi'),
              ),
              trailing: Wrap(
                spacing: 4,
                children: <Widget>[
                  IconButton(
                    tooltip: category.isLocked ? 'Buka kunci' : 'Kunci',
                    onPressed: _saving || category.archived
                        ? null
                        : () => _mutate(
                              () => widget.repository.setCategoryState(
                                category: category,
                                locked: !category.isLocked,
                              ),
                            ),
                    icon: Icon(category.isLocked ? Icons.lock : Icons.lock_open),
                  ),
                  IconButton(
                    tooltip: category.archived ? 'Pulihkan' : 'Arsipkan',
                    onPressed: _saving
                        ? null
                        : () => _mutate(
                              () => widget.repository.setCategoryState(
                                category: category,
                                archived: !category.archived,
                              ),
                            ),
                    icon: Icon(
                      category.archived ? Icons.unarchive : Icons.archive_outlined,
                    ),
                  ),
                ],
              ),
            ),
          ),
      ],
    );
  }

  Widget _topicsSection(SettingsWorkflowData data) {
    final configuration = data.configuration;
    final selectable = configuration.availableCategories
        .where((category) => !_topicIds.contains(category.id))
        .toList(growable: false);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        _sectionTitle('Topik berperingkat'),
        Text(
          '${_topicIds.length}/${configuration.limits.maxTopics} topik · '
          '${configuration.limits.activeTopicSlots} peringkat teratas aktif.',
        ),
        if (selectable.isNotEmpty) ...<Widget>[
          const SizedBox(height: 8),
          DropdownButtonFormField<String>(
            key: const ValueKey('settings-add-topic'),
            value: null,
            decoration: const InputDecoration(labelText: 'Tambahkan kategori ke topik'),
            items: selectable
                .map(
                  (category) => DropdownMenuItem<String>(
                    value: category.id,
                    child: Text(category.name),
                  ),
                )
                .toList(growable: false),
            onChanged: _saving ? null : (categoryId) => _addTopic(categoryId, configuration),
          ),
        ],
        const SizedBox(height: 8),
        if (_topicIds.isEmpty)
          const Text('Belum ada topik. Tambahkan kategori dari daftar di atas.')
        else
          ReorderableListView.builder(
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            itemCount: _topicIds.length,
            onReorder: _saving ? (_, __) {} : _reorderTopics,
            itemBuilder: (context, index) {
              final categoryId = _topicIds[index];
              final category = configuration.categoryById(categoryId);
              final active = index < configuration.limits.activeTopicSlots;
              return ListTile(
                key: ValueKey('settings-topic-$categoryId'),
                leading: ReorderableDragStartListener(
                  index: index,
                  child: const Icon(Icons.drag_handle),
                ),
                title: Text('${index + 1}. ${category?.name ?? "Kategori #${index + 1}"}'),
                subtitle: Text(
                  active
                      ? 'Slot aktif harian'
                      : 'Di luar slot aktif; dapat disematkan sementara',
                ),
                trailing: Wrap(
                  children: <Widget>[
                    if (!active)
                      IconButton(
                        key: ValueKey('settings-pin-topic-$categoryId'),
                        tooltip: 'Sematkan sementara',
                        onPressed: _saving
                            ? null
                            : () => _mutate(
                                  () => widget.repository.pinTopic(categoryId),
                                ),
                        icon: const Icon(Icons.push_pin_outlined),
                      ),
                    IconButton(
                      tooltip: 'Hapus dari topik',
                      onPressed: _saving
                          ? null
                          : () => _setState(() => _topicIds.removeAt(index)),
                      icon: const Icon(Icons.remove_circle_outline),
                    ),
                  ],
                ),
              );
            },
          ),
        const SizedBox(height: 8),
        FilledButton.tonal(
          key: const ValueKey('settings-save-topics'),
          onPressed: _saving || _topicIds.isEmpty
              ? null
              : () => _mutate(() => widget.repository.replaceTopics(_topicIds)),
          child: const Text('Simpan urutan topik'),
        ),
      ],
    );
  }

  Widget _plansSection(SettingsWorkflowData data) {
    final configuration = data.configuration;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        _sectionTitle('Rencana topik'),
        Text('${configuration.plans.length}/${configuration.limits.maxPlans} rencana tersimpan.'),
        ...configuration.plans.map(
          (plan) => ListTile(
            key: ValueKey('settings-plan-${plan.id}'),
            contentPadding: EdgeInsets.zero,
            title: Text('${plan.startDate} — ${plan.endDate}'),
            subtitle: Text(
              '${plan.categoryIds.length} topik · '
              '${plan.generationConfig['min_reports']}-${plan.generationConfig['max_reports']} laporan',
            ),
          ),
        ),
        const SizedBox(height: 8),
        _textField(_planStart, 'Mulai (YYYY-MM-DD)', 'settings-plan-start'),
        const SizedBox(height: 8),
        _textField(_planEnd, 'Selesai (YYYY-MM-DD)', 'settings-plan-end'),
        const SizedBox(height: 8),
        _numberField(_planMinimum, 'Minimum laporan rencana', 'settings-plan-min'),
        const SizedBox(height: 8),
        _numberField(_planMaximum, 'Maksimum laporan rencana', 'settings-plan-max'),
        const SizedBox(height: 8),
        Wrap(
          spacing: 8,
          children: configuration.availableCategories
              .map(
                (category) => FilterChip(
                  key: ValueKey('settings-plan-category-${category.id}'),
                  label: Text(category.name),
                  selected: _planCategoryIds.contains(category.id),
                  onSelected: _saving
                      ? null
                      : (selected) => _setState(() {
                            if (selected) {
                              _planCategoryIds.add(category.id);
                            } else {
                              _planCategoryIds.remove(category.id);
                            }
                          }),
                ),
              )
              .toList(growable: false),
        ),
        const SizedBox(height: 8),
        FilledButton.tonal(
          key: const ValueKey('settings-create-plan'),
          onPressed: _saving ? null : () => _createPlan(configuration),
          child: const Text('Simpan rencana topik'),
        ),
      ],
    );
  }

  Widget _modelRoutesSection(SettingsWorkflowData data) {
    final routes = _routeEdits.values.toList(growable: false)
      ..sort((left, right) => left.routeKey.compareTo(right.routeKey));
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        _sectionTitle('Urutan model Gemini'),
        const Text(
          'Setiap rute menggunakan empat model yang diizinkan. Urutan disimpan per rute.',
        ),
        const SizedBox(height: 8),
        ...routes.map((route) => _routeEditor(route)),
      ],
    );
  }

  Widget _routeEditor(GeminiRouteConfiguration route) {
    return Card(
      key: ValueKey('settings-route-${route.routeKey}'),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(route.routeKey, style: const TextStyle(fontWeight: FontWeight.bold)),
            ReorderableListView.builder(
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              itemCount: route.modelOrder.length,
              onReorder: _saving ? (_, __) {} : (from, to) => _reorderRoute(route, from, to),
              itemBuilder: (context, index) => ListTile(
                key: ValueKey('settings-route-${route.routeKey}-${route.modelOrder[index]}'),
                leading: ReorderableDragStartListener(
                  index: index,
                  child: const Icon(Icons.drag_handle),
                ),
                title: Text('${index + 1}. ${route.modelOrder[index]}'),
              ),
            ),
            Align(
              alignment: Alignment.centerRight,
              child: TextButton(
                key: ValueKey('settings-save-route-${route.routeKey}'),
                onPressed: _saving
                    ? null
                    : () => _mutate(() => widget.repository.saveModelRoute(route)),
                child: const Text('Simpan Urutan Rute'),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _modelUploadSection(SettingsWorkflowData data) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        _sectionTitle('Model personalisasi'),
        const Text('Pilih ONNX privat, lalu masukkan manifest dan metrics JSON yang telah divalidasi.'),
        const SizedBox(height: 8),
        OutlinedButton.icon(
          key: const ValueKey('settings-pick-onnx'),
          onPressed: _saving ? null : _pickModel,
          icon: const Icon(Icons.upload_file),
          label: Text(_pickedModel == null ? 'Pilih berkas ONNX' : _pickedModel!.name),
        ),
        const SizedBox(height: 8),
        _textField(_manifest, 'Manifest JSON', 'settings-model-manifest'),
        const SizedBox(height: 8),
        _textField(_metrics, 'Metrics JSON', 'settings-model-metrics'),
        const SizedBox(height: 8),
        FilledButton.tonal(
          key: const ValueKey('settings-upload-model'),
          onPressed: _saving ? null : () => _uploadModel(data),
          child: const Text('Unggah dan validasi model'),
        ),
        const SizedBox(height: 12),
        if (data.modelStatuses.isEmpty)
          const Text('Belum ada model dari Core.')
        else
          ...data.modelStatuses.map(
            (model) => ListTile(
              key: ValueKey('settings-model-${model.artifactId}-${model.artifactVersion}'),
              contentPadding: EdgeInsets.zero,
              title: Text('${model.artifactId} · ${model.artifactVersion}'),
              subtitle: Text(
                model.active
                    ? 'Aktif · assignment v${model.assignmentVersion}'
                    : model.lifecycleState,
              ),
              trailing: model.lifecycleState == 'registered'
                  ? TextButton(
                      key: ValueKey('settings-activate-${model.artifactId}-${model.artifactVersion}'),
                      onPressed: _saving
                          ? null
                          : () => _mutate(
                                () => widget.repository.activateModel(
                                  model: model,
                                  expectedPreviousAssignmentVersion:
                                      data.activeModelAssignmentVersion,
                                ),
                              ),
                      child: const Text('Aktifkan'),
                    )
                  : null,
            ),
          ),
        if (data.modelStatuses.any((status) => status.active))
          Align(
            alignment: Alignment.centerLeft,
            child: OutlinedButton(
              key: const ValueKey('settings-rollback-model'),
              onPressed: _saving
                  ? null
                  : () => _mutate(
                        () => widget.repository.rollbackModel(
                          data.activeModelAssignmentVersion,
                        ),
                      ),
              child: const Text('Kembalikan model aktif'),
            ),
          ),
      ],
    );
  }

  Widget _readerPreferencesSection() {
    final preferences = widget.readerPreferences.preferences;
    final percent = (preferences.fontScale * 100).round();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        _sectionTitle('Preferensi reader'),
        DropdownButtonFormField<ReaderTheme>(
          key: const ValueKey('settings-reader-theme'),
          value: preferences.theme,
          decoration: const InputDecoration(labelText: 'Tema reader'),
          items: ReaderTheme.values
              .map(
                (theme) => DropdownMenuItem<ReaderTheme>(
                  value: theme,
                  child: Text(theme.name),
                ),
              )
              .toList(growable: false),
          onChanged: (theme) {
            if (theme != null) widget.readerPreferences.setTheme(theme);
          },
        ),
        const SizedBox(height: 12),
        Semantics(
          label: 'Ukuran teks reader $percent persen',
          value: '$percent persen',
          child: Slider(
            key: const ValueKey('settings-reader-font-scale'),
            min: 1,
            max: 2,
            divisions: 4,
            value: preferences.fontScale,
            semanticFormatterCallback: (_) => '$percent persen',
            onChanged: widget.readerPreferences.setFontScale,
          ),
        ),
        Text('Ukuran teks: $percent%'),
        if (widget.readerPreferences.syncError != null)
          Text(widget.readerPreferences.syncError!),
      ],
    );
  }
}
