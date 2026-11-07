/// Memverifikasi draft lokal dan retry tidak bercampur antar akun atau room.
library;

import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:cortex_research_client/features/format_studio/studio_draft_store.dart';

const account = '9cf8ccea-9f36-4a71-b663-8dea6c280d3f';
const otherAccount = '19a0059d-7429-404f-8b0f-96e015f10e92';
const room = 'f2cef60a-c868-4256-bad6-ef2547abc896';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() => FlutterSecureStorage.setMockInitialValues({}));
  test(
    'editor and uncertain intent restore independently within account scope',
    () async {
      final store = StudioDraftStore();
      final outbox = {
        'request_id': account,
        'expected_version': 3,
        'action': 'messages',
        'payload': {'text': 'Try this'},
      };
      await store.save(
        account,
        room,
        StudioDraft(text: 'Next feedback', outbox: outbox),
      );
      final restored = await StudioDraftStore().load(account, room);
      expect(restored.text, 'Next feedback');
      expect(restored.outbox, outbox);
      expect((await store.load(otherAccount, room)).outbox, isNull);
      expect((await store.load(account, otherAccount)).text, isEmpty);
      await store.clear(account, room);
      expect((await store.load(account, room)).text, isEmpty);
    },
  );
  test('malformed scope and oversized editor cannot be stored', () async {
    final store = StudioDraftStore();
    expect(
      () => store.save('bad', room, const StudioDraft()),
      throwsFormatException,
    );
    expect(
      () => store.save(account, room, StudioDraft(text: 'x' * 6001)),
      throwsFormatException,
    );
  });
}
