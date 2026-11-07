/// Identitas format bersama yang memisahkan preferensi dari revisi pekerjaan.
library;

import '../../core/api/json_codec.dart';
import '../../core/api/request_ids.dart';
import '../report_pipeline/report_pipeline_models.dart';

/// Menyimpan identitas format tanpa mengunci revisi pilihan default.
class FormatIdentity {
  /// Memvalidasi identitas bawaan atau ID format custom yang stabil.
  FormatIdentity({required this.key, required this.isCustom}) {
    if (isCustom
        ? !isUuidValue(key)
        : !supportedPipelineVersions.contains(key)) {
      throw const FormatException('Unsupported format identity');
    }
  }

  final String key;
  final bool isCustom;

  /// Membandingkan identitas tanpa mencampurkan revisi laporan tersimpan.
  @override
  bool operator ==(Object other) =>
      other is FormatIdentity && other.key == key && other.isCustom == isCustom;

  @override
  int get hashCode => Object.hash(key, isCustom);
}

/// Mengunci revisi yang benar-benar dipakai pada pengajuan pekerjaan.
class ResolvedFormatReference {
  /// Menolak revisi yang tidak valid sebelum request dikirim.
  ResolvedFormatReference({required this.identity, required this.revision}) {
    if (revision < 1) throw const FormatException('Invalid format revision');
  }

  final FormatIdentity identity;
  final int revision;

  /// Membentuk referensi pada endpoint pengajuan Manual, Explore dan Reports bersama.
  Map<String, Object?> toSubmissionFields() => identity.isCustom
      ? {'format_id': identity.key, 'format_revision': revision}
      : {'pipeline_version': identity.key};

  /// Membentuk field generasi tanpa menyisipkan UUID ke pipeline_version.
  Map<String, Object?> toGenerationFields() => identity.isCustom
      ? {'format_id': identity.key, 'revision': revision}
      : {'pipeline_version': identity.key};
}

/// Satu pilihan katalog yang memiliki label dari server dan revisi terbit.
class ReportFormatOption {
  /// Mengikat label katalog pada referensi yang dapat diajukan.
  const ReportFormatOption({required this.name, required this.reference});

  final String name;
  final ResolvedFormatReference reference;

  /// Mendekode format bawaan maupun custom tanpa mengandalkan engine sebagai ID.
  factory ReportFormatOption.fromJson(Map<String, Object?> json) {
    final kind = requireJsonString(json, 'kind');
    if (kind != 'builtin' && kind != 'custom') {
      throw const FormatException('Unknown format kind');
    }
    final custom = kind == 'custom';
    final key = custom
        ? requireJsonUuid(json, 'format_id')
        : requireJsonString(json, 'pipeline_version');
    if (json['format_key'] != key) {
      throw const FormatException('Inconsistent format identity');
    }
    if (custom && json['pipeline_version'] != 'custom_format_v1') {
      throw const FormatException('Unsupported custom engine');
    }
    return ReportFormatOption(
      name: requireJsonString(json, 'name'),
      reference: ResolvedFormatReference(
        identity: FormatIdentity(key: key, isCustom: custom),
        revision: requireJsonInt(json, 'revision'),
      ),
    );
  }
}
