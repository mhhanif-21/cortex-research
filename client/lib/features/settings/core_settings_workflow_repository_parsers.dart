// Bagian dari core_settings_workflow_repository.dart: parser muatan Core.

part of 'core_settings_workflow_repository.dart';

extension CoreSettingsWorkflowParsers on CoreSettingsWorkflowRepository {
  ServerSettings _settingsFromPayload(
    Object? payload,
    ConfigurationLimits limits,
  ) {
    final value = _map(payload, 'Respons pengaturan tidak valid.');
    final generation = _map(
      value['generation_config'],
      'Konfigurasi quota tidak valid.',
    );
    final personalization = _map(
      value['personalization_config'],
      'Konfigurasi personalisasi tidak valid.',
    );
    return ServerSettings(
      timezone: _string(value['timezone'], 'timezone'),
      fetchTime: _string(value['fetch_time'], 'fetch_time'),
      notificationTime: _string(
        value['notification_time'],
        'notification_time',
      ),
      reminderTime: _string(value['reminder_time'], 'reminder_time'),
      generationConfig: <String, Object?>{
        ...generation,
        'min_reports': _intOr(generation['min_reports'], limits.minReports),
        'max_reports': _intOr(generation['max_reports'], limits.maxReports),
      },
      personalizationConfig: personalization,
      version: _int(value['version'], 'version'),
    );
  }

  SettingsConfiguration _configurationFromPayload(Object? payload) {
    final value = _map(payload, 'Respons konfigurasi tidak valid.');
    final limitsPayload = _map(
      value['limits'],
      'Batas konfigurasi tidak valid.',
    );
    final limits = ConfigurationLimits(
      maxTopics: _int(limitsPayload['max_topics'], 'max_topics'),
      activeTopicSlots: _int(
        limitsPayload['active_topic_slots'],
        'active_topic_slots',
      ),
      maxPlans: _int(limitsPayload['max_plans'], 'max_plans'),
      minReports: _int(limitsPayload['min_reports'], 'min_reports'),
      maxReports: _int(limitsPayload['max_reports'], 'max_reports'),
    );
    return SettingsConfiguration(
      tenantId: _string(value['tenant_id'], 'tenant_id'),
      userId: _string(value['user_id'], 'user_id'),
      currentGoal: value['current_goal'] is String
          ? (value['current_goal'] as String).trim()
          : null,
      categories: _list(
        value['categories'],
        'categories',
      ).map((item) => _categoryFromPayload(item)).toList(growable: false),
      topicSlots: _list(
        value['topic_slots'],
        'topic_slots',
      ).map((item) => _topicFromPayload(item)).toList(growable: false),
      plans: _list(
        value['plans'],
        'plans',
      ).map((item) => _planFromPayload(item)).toList(growable: false),
      limits: limits,
    );
  }

  SettingsCategory _categoryFromPayload(Object? payload) {
    final value = _map(payload, 'Kategori dari Core tidak valid.');
    return SettingsCategory(
      id: _string(value['id'], 'category.id'),
      name: _string(value['name'], 'category.name'),
      description: value['description'] is String
          ? (value['description'] as String).trim()
          : null,
      isLocked: _bool(value['is_locked'], 'category.is_locked'),
      archived: _bool(value['archived'], 'category.archived'),
      version: _int(value['version'], 'category.version'),
    );
  }

  CategoryCatalog _categoryCatalogFromPayload(Object? payload) {
    final value = _map(payload, 'Katalog kategori tidak valid.');
    final groups = _list(value['groups'], 'groups')
        .map((groupPayload) {
          final group = _map(groupPayload, 'Kategori induk tidak valid.');
          final groupKey = _string(group['key'], 'catalog.group.key');
          return CategoryCatalogGroup(
            key: groupKey,
            name: _string(group['name'], 'catalog.group.name'),
            subcategories:
                _list(group['subcategories'], 'catalog.group.subcategories')
                    .map((subPayload) {
                      final sub = _map(subPayload, 'Subkategori tidak valid.');
                      return CategoryCatalogSubcategory(
                        key: _string(sub['key'], 'catalog.subcategory.key'),
                        name: _string(sub['name'], 'catalog.subcategory.name'),
                        arxivCategory: _string(
                          sub['arxiv_category'],
                          'catalog.subcategory.arxiv_category',
                        ),
                        parentKey: groupKey,
                      );
                    })
                    .toList(growable: false),
          );
        })
        .toList(growable: false);
    return CategoryCatalog(
      source: _string(value['source'], 'catalog.source'),
      groups: groups,
    );
  }

  RankedTopic _topicFromPayload(Object? payload) {
    final value = _map(payload, 'Topik dari Core tidak valid.');
    return RankedTopic(
      categoryId: _string(value['category_id'], 'topic.category_id'),
      rank: _int(value['rank'], 'topic.rank'),
      isActive: _bool(value['is_active'], 'topic.is_active'),
      temporaryPin: _bool(value['temporary_pin'], 'topic.temporary_pin'),
    );
  }

  TopicPlanSummary _planFromPayload(Object? payload) {
    final value = _map(payload, 'Rencana topik dari Core tidak valid.');
    final config = _map(
      value['generation_config'],
      'Quota rencana tidak valid.',
    );
    return TopicPlanSummary(
      id: _string(value['id'], 'plan.id'),
      startDate: _string(value['start_date'], 'plan.start_date'),
      endDate: _string(value['end_date'], 'plan.end_date'),
      status: _string(value['status'], 'plan.status'),
      categoryIds: _list(value['category_ids'], 'plan.category_ids')
          .map((item) => _string(item, 'plan.category_id'))
          .toList(growable: false),
      generationConfig: <String, int>{
        'min_reports': _int(config['min_reports'], 'plan.min_reports'),
        'max_reports': _int(config['max_reports'], 'plan.max_reports'),
      },
    );
  }

  Map<String, Object?> _jsonObject(String source, String errorMessage) {
    try {
      final decoded = jsonDecode(source);
      return _map(decoded, errorMessage);
    } on FormatException {
      throw SettingsWorkflowFailure(
        errorMessage,
        kind: ApiErrorKind.validation,
      );
    }
  }

  Map<String, Object?> _map(Object? payload, String errorMessage) {
    try {
      return requireJsonObject(payload);
    } on FormatException {
      throw SettingsWorkflowFailure(
        errorMessage,
        kind: ApiErrorKind.unexpected,
      );
    }
  }

  List<Object?> _list(Object? payload, String field) {
    if (payload is! List) {
      throw SettingsWorkflowFailure('Respons $field tidak valid.');
    }
    return List<Object?>.unmodifiable(payload);
  }

  String _string(Object? value, String field) {
    if (value is String && value.trim().isNotEmpty) return value.trim();
    throw SettingsWorkflowFailure('Respons $field tidak valid.');
  }

  int _int(Object? value, String field) {
    if (value is int) return value;
    throw SettingsWorkflowFailure('Respons $field tidak valid.');
  }

  int _intOr(Object? value, int serverProvidedFallback) =>
      value is int ? value : serverProvidedFallback;

  bool _bool(Object? value, String field) {
    if (value is bool) return value;
    throw SettingsWorkflowFailure('Respons $field tidak valid.');
  }
}
