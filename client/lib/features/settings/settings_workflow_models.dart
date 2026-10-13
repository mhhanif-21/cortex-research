// Purpose: memodelkan state pengaturan durable, rute Gemini, dan ONNX.
// Setiap nilai berasal dari respons Core terautentikasi atau suntingan pengguna eksplisit; tidak ada default rilis yang direkayasa fitur ini.

import '../../core/api/api_models.dart';
import '../report_pipeline/report_pipeline_models.dart';

class SettingsWorkflowFailure implements Exception {
  const SettingsWorkflowFailure(this.message, {this.kind});

  final String message;
  final ApiErrorKind? kind;

  bool get isConflict => kind == ApiErrorKind.conflict;

  @override
  String toString() => message;
}

class ServerSettings {
  const ServerSettings({
    required this.timezone,
    required this.fetchTime,
    required this.notificationTime,
    required this.reminderTime,
    required this.generationConfig,
    required this.personalizationConfig,
    required this.version,
  });

  final String timezone;
  final String fetchTime;
  final String notificationTime;
  final String reminderTime;
  final Map<String, Object?> generationConfig;
  final Map<String, Object?> personalizationConfig;
  final int version;

  int get minReports => generationConfig['min_reports'] as int;
  int get maxReports => generationConfig['max_reports'] as int;
  bool get trainingHelp => personalizationConfig['training_help'] as bool;
  String get defaultPipelineVersion =>
      (generationConfig['default_pipeline_version'] as String?) ??
      htmlSinglePaperV2;

  Map<String, Object?> toPatch({
    required String fetchTime,
    required String notificationTime,
    required String reminderTime,
    required int minReports,
    required int maxReports,
    required bool trainingHelp,
    required String defaultPipelineVersion,
  }) {
    return <String, Object?>{
      'timezone': timezone,
      'fetch_time': fetchTime,
      'notification_time': notificationTime,
      'reminder_time': reminderTime,
      'generation_config': <String, Object?>{
        ...generationConfig,
        'min_reports': minReports,
        'max_reports': maxReports,
        'default_pipeline_version': defaultPipelineVersion,
      },
      'personalization_config': <String, Object?>{
        ...personalizationConfig,
        'training_help': trainingHelp,
      },
      'base_version': version,
    };
  }
}

class ConfigurationLimits {
  const ConfigurationLimits({
    required this.maxTopics,
    required this.activeTopicSlots,
    required this.maxPlans,
    required this.minReports,
    required this.maxReports,
  });

  final int maxTopics;
  final int activeTopicSlots;
  final int maxPlans;
  final int minReports;
  final int maxReports;
}

class SettingsCategory {
  const SettingsCategory({
    required this.id,
    required this.name,
    required this.isLocked,
    required this.archived,
    required this.version,
    this.description,
  });

  final String id;
  final String name;
  final String? description;
  final bool isLocked;
  final bool archived;
  final int version;
}

class RankedTopic {
  const RankedTopic({
    required this.categoryId,
    required this.rank,
    required this.isActive,
    required this.temporaryPin,
  });

  final String categoryId;
  final int rank;
  final bool isActive;
  final bool temporaryPin;
}

class TopicPlanSummary {
  const TopicPlanSummary({
    required this.id,
    required this.startDate,
    required this.endDate,
    required this.status,
    required this.categoryIds,
    required this.generationConfig,
  });

  final String id;
  final String startDate;
  final String endDate;
  final String status;
  final List<String> categoryIds;
  final Map<String, int> generationConfig;
}

class SettingsConfiguration {
  const SettingsConfiguration({
    required this.tenantId,
    required this.userId,
    required this.categories,
    required this.topicSlots,
    required this.plans,
    required this.limits,
    this.currentGoal,
  });

  final String tenantId;
  final String userId;
  final String? currentGoal;
  final List<SettingsCategory> categories;
  final List<RankedTopic> topicSlots;
  final List<TopicPlanSummary> plans;
  final ConfigurationLimits limits;

  List<SettingsCategory> get availableCategories => categories
      .where((category) => !category.archived)
      .toList(growable: false);

  SettingsCategory? categoryById(String id) {
    for (final category in categories) {
      if (category.id == id) return category;
    }
    return null;
  }
}

class GeminiRouteConfiguration {
  const GeminiRouteConfiguration({
    required this.routeKey,
    required this.modelOrder,
    required this.version,
  });

  final String routeKey;
  final List<String> modelOrder;
  final int version;
}

class PersonalizationModelStatus {
  const PersonalizationModelStatus({
    required this.artifactId,
    required this.artifactVersion,
    required this.lifecycleState,
    required this.active,
    this.assignmentVersion,
  });

  final String artifactId;
  final String artifactVersion;
  final String lifecycleState;
  final bool active;
  final int? assignmentVersion;
}

class SettingsWorkflowData {
  const SettingsWorkflowData({
    required this.settings,
    required this.configuration,
    required this.categoryCatalog,
    required this.modelRoutes,
    required this.modelStatuses,
  });

  final ServerSettings settings;
  final SettingsConfiguration configuration;
  final CategoryCatalog categoryCatalog;
  final List<GeminiRouteConfiguration> modelRoutes;
  final List<PersonalizationModelStatus> modelStatuses;

  int get activeModelAssignmentVersion {
    for (final status in modelStatuses) {
      if (status.active) return status.assignmentVersion ?? 0;
    }
    return 0;
  }
}

/// Satu subkategori sistem pada katalog dua tingkat.
class CategoryCatalogSubcategory {
  const CategoryCatalogSubcategory({
    required this.key,
    required this.name,
    required this.arxivCategory,
    required this.parentKey,
  });

  final String key;
  final String name;
  final String arxivCategory;
  final String parentKey;
}

/// Kategori induk sistem beserta seluruh subkategorinya.
class CategoryCatalogGroup {
  const CategoryCatalogGroup({
    required this.key,
    required this.name,
    required this.subcategories,
  });

  final String key;
  final String name;
  final List<CategoryCatalogSubcategory> subcategories;
}

/// Katalog kategori sistem dua tingkat dengan asal sumbernya.
class CategoryCatalog {
  const CategoryCatalog({required this.source, required this.groups});

  final String source;
  final List<CategoryCatalogGroup> groups;

  /// Mencari subkategori katalog berdasarkan kuncinya.
  CategoryCatalogSubcategory? subcategoryByKey(String key) {
    for (final group in groups) {
      for (final subcategory in group.subcategories) {
        if (subcategory.key == key) return subcategory;
      }
    }
    return null;
  }
}

class PickedOnnxFile {
  const PickedOnnxFile({
    required this.name,
    required this.bytes,
    this.contentType = 'application/onnx',
  });

  final String name;
  final List<int> bytes;
  final String contentType;
}

abstract interface class ModelArtifactPicker {
  Future<PickedOnnxFile?> pickOnnx();
}
