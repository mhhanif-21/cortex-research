// Purpose: manage the editable settings form and deterministic save boundary.
// Boundary: validation is field-specific and never discards valid sibling edits.

import 'package:flutter/foundation.dart';

import 'settings_models.dart';

abstract interface class SettingsRepository {
  Future<SettingsSnapshot> save(SettingsSnapshot settings);
}

class FakeSettingsRepository implements SettingsRepository {
  FakeSettingsRepository({required this.saved});

  SettingsSnapshot saved;

  @override
  Future<SettingsSnapshot> save(SettingsSnapshot settings) async {
    saved = settings.copyWith(version: saved.version + 1);
    return saved;
  }
}

class SettingsController extends ChangeNotifier {
  SettingsController({required this.repository, required SettingsSnapshot initial})
      : _snapshot = initial,
        fetchTime = initial.fetchTime,
        notificationTime = initial.notificationTime,
        goal = initial.goal,
        topic = initial.topic,
        category = initial.category,
        trainingHelp = initial.trainingHelp;

  final SettingsRepository repository;
  final SettingsSnapshot _snapshot;

  String fetchTime;
  String notificationTime;
  String goal;
  String topic;
  String category;
  bool trainingHelp;
  Map<String, String> fieldErrors = <String, String>{};
  bool isSaving = false;
  bool saved = false;

  void update({String? fetch, String? notification, String? newGoal, String? newTopic, String? newCategory}) {
    if (fetch != null) fetchTime = fetch;
    if (notification != null) notificationTime = notification;
    if (newGoal != null) goal = newGoal;
    if (newTopic != null) topic = newTopic;
    if (newCategory != null) category = newCategory;
    saved = false;
    notifyListeners();
  }

  void setTrainingHelp(bool value) {
    trainingHelp = value;
    saved = false;
    notifyListeners();
  }

  Future<bool> saveChanges() async {
    fieldErrors = SettingsValidation.validate(
      fetchTime: fetchTime,
      notificationTime: notificationTime,
      goal: goal,
      topic: topic,
      category: category,
    );
    saved = false;
    if (fieldErrors.isNotEmpty) {
      notifyListeners();
      return false;
    }
    isSaving = true;
    notifyListeners();
    try {
      await repository.save(
        _snapshot.copyWith(
          timezone: 'Asia/Jakarta',
          fetchTime: fetchTime,
          notificationTime: notificationTime,
          goal: goal.trim(),
          topic: topic.trim(),
          category: category,
          trainingHelp: trainingHelp,
        ),
      );
      saved = true;
      return true;
    } finally {
      isSaving = false;
      notifyListeners();
    }
  }
}
