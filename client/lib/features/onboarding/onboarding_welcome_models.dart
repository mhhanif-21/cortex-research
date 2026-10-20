// Menyediakan model dan helper tampilan untuk wizard onboarding tiga langkah.
// Nilai format berasal dari kontrak pipeline yang sudah dipakai fitur laporan.

import 'package:flutter/material.dart';

import '../report_pipeline/report_pipeline_models.dart';

/// Menetapkan batas maksimal topik yang boleh dipilih saat onboarding.
const onboardingMaxTopics = 10;

/// Menyimpan satu opsi format bawaan beserta deskripsi tampilannya.
class OnboardingFormatOption {
  /// Membuat opsi format dengan versi pipeline dan teks pendukung.
  const OnboardingFormatOption({
    required this.version,
    required this.label,
    required this.description,
  });

  final String version;
  final String label;
  final String description;
}

/// Menyediakan deskripsi singkat untuk setiap format bawaan.
const onboardingFormatDescriptions = <String, String>{
  htmlSinglePaperV2: 'Walks through the paper section by section',
  proseSummaryV1: 'A short narrative of the paper',
  aspectMatrixV1: 'The paper compared across key aspects',
  numberFactsV1: 'Key numbers and results in one place',
  criticalReviewV1: 'Strengths, weaknesses and open questions',
};

/// Menyusun lima format bawaan dengan label dari kontrak pipeline laporan.
final List<OnboardingFormatOption> onboardingFormatOptions =
    <OnboardingFormatOption>[
      for (final version in const <String>[
        htmlSinglePaperV2,
        proseSummaryV1,
        aspectMatrixV1,
        numberFactsV1,
        criticalReviewV1,
      ])
        OnboardingFormatOption(
          version: version,
          label: reportFormatLabels[version] ?? version,
          description: onboardingFormatDescriptions[version] ?? '',
        ),
    ];

/// Mengurai nilai "HH:mm" dari server menjadi waktu lokal yang aman.
TimeOfDay? parseOnboardingTime(String value) {
  final parts = value.split(':');
  final hour = parts.isNotEmpty ? int.tryParse(parts.first) : null;
  final minute = parts.length > 1 ? int.tryParse(parts[1]) : null;
  if (hour == null || minute == null || hour > 23 || minute > 59) {
    return null;
  }
  return TimeOfDay(hour: hour, minute: minute);
}

/// Memformat waktu lokal menjadi "HH:mm" untuk dikirim ke server.
String formatOnboardingTime(TimeOfDay time) {
  final hour = time.hour.toString().padLeft(2, '0');
  final minute = time.minute.toString().padLeft(2, '0');
  return '$hour:$minute';
}
