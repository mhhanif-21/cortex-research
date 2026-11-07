/// Penyimpanan draft dan intent terkirim yang terisolasi per akun serta room.
library;

import 'dart:convert';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import '../../core/api/json_codec.dart';
import '../../core/api/request_ids.dart';

/// Snapshot input yang belum dikirim dan envelope retry yang berbeda.
class StudioDraft {
  /// Menyimpan teks editor tanpa menganggapnya sebagai pesan yang sudah terkirim.
  const StudioDraft({this.text = '', this.outbox});
  final String text;
  final Map<String, Object?>? outbox;
}

/// Mengodekan satu snapshot atomik dalam penyimpanan aman platform.
class StudioDraftStore {
  /// Memakai adapter platform atau adapter pengujian dengan kontrak yang sama.
  StudioDraftStore({FlutterSecureStorage? storage})
    : _storage = storage ?? const FlutterSecureStorage();
  final FlutterSecureStorage _storage;

  /// Memastikan kunci tidak pernah mengandung token atau bercampur akun lain.
  String _key(String accountId, String roomId) {
    if (!isUuidValue(accountId) || !isUuidValue(roomId)) {
      throw const FormatException('Invalid draft scope');
    }
    return 'cortex.studio.v1.$accountId.$roomId';
  }

  /// Memulihkan snapshot tanpa mengirim outbox secara otomatis.
  Future<StudioDraft> load(String accountId, String roomId) async {
    final stored = await _storage.read(key: _key(accountId, roomId));
    if (stored == null) return const StudioDraft();
    final json = requireJsonObject(jsonDecode(stored));
    final text = json['text'];
    if (text is! String || text.length > 6000) {
      throw const FormatException('Invalid stored draft');
    }
    final outbox = json['outbox'] == null
        ? null
        : requireJsonObject(json['outbox']);
    if (outbox != null) {
      requireJsonUuid(outbox, 'request_id');
      if (requireJsonInt(outbox, 'expected_version') < 1 ||
          !const {
            'messages',
            'examples',
            'continue',
            'summary',
            'publish',
          }.contains(outbox['action'])) {
        throw const FormatException('Invalid stored intent');
      }
      requireJsonObject(outbox['payload']);
    }
    return StudioDraft(
      text: text,
      outbox: outbox == null ? null : Map.unmodifiable(outbox),
    );
  }

  /// Menulis input dan intent sebagai satu nilai agar retry tidak kehilangan ID.
  Future<void> save(String accountId, String roomId, StudioDraft draft) {
    if (draft.text.length > 6000) {
      throw const FormatException('Draft is too long');
    }
    return _storage.write(
      key: _key(accountId, roomId),
      value: jsonEncode({'text': draft.text, 'outbox': draft.outbox}),
    );
  }

  /// Menghapus snapshot akun tertentu setelah pengguna membuang draft secara nyata.
  Future<void> clear(String accountId, String roomId) =>
      _storage.delete(key: _key(accountId, roomId));
}
