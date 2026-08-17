// Purpose: model the T02 settings form and field-level validation boundary.
// Boundary: persisted timestamps remain UTC elsewhere; user-entered schedule
// values are explicitly interpreted in Asia/Jakarta for this local MVP.

class SettingsSnapshot {
  const SettingsSnapshot({
    required this.timezone,
    required this.fetchTime,
    required this.notificationTime,
    required this.goal,
    required this.topic,
    required this.category,
    required this.trainingHelp,
    this.version = 1,
  });

  final String timezone;
  final String fetchTime;
  final String notificationTime;
  final String goal;
  final String topic;
  final String category;
  final bool trainingHelp;
  final int version;

  SettingsSnapshot copyWith({
    String? timezone,
    String? fetchTime,
    String? notificationTime,
    String? goal,
    String? topic,
    String? category,
    bool? trainingHelp,
    int? version,
  }) {
    return SettingsSnapshot(
      timezone: timezone ?? this.timezone,
      fetchTime: fetchTime ?? this.fetchTime,
      notificationTime: notificationTime ?? this.notificationTime,
      goal: goal ?? this.goal,
      topic: topic ?? this.topic,
      category: category ?? this.category,
      trainingHelp: trainingHelp ?? this.trainingHelp,
      version: version ?? this.version,
    );
  }
}

class SettingsValidation {
  static Map<String, String> validate({
    required String fetchTime,
    required String notificationTime,
    required String goal,
    required String topic,
    required String category,
  }) {
    final errors = <String, String>{};
    if (!_isTime(fetchTime)) {
      errors['fetchTime'] = 'Gunakan format HH:MM untuk Asia/Jakarta.';
    }
    if (!_isTime(notificationTime)) {
      errors['notificationTime'] = 'Gunakan format HH:MM untuk Asia/Jakarta.';
    }
    if (goal.trim().isEmpty) errors['goal'] = 'Goal wajib diisi.';
    if (topic.trim().isEmpty) errors['topic'] = 'Topik wajib diisi.';
    if (category.trim().isEmpty) errors['category'] = 'Kategori wajib dipilih.';
    return errors;
  }

  static bool _isTime(String value) {
    return RegExp(r'^(?:[01]\d|2[0-3]):[0-5]\d$').hasMatch(value);
  }
}
