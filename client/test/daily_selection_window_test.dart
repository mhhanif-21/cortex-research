// Memverifikasi deadline persisten tidak bergantung pada tanggal label daftar.
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_repository.dart';

/// Menguji deadline sebelum/sesudah batas serta finalisasi user dan LLM.
void main() {
  test(
    'previous date stays selectable within deadline and closes after it',
    () {
      final now = DateTime.now().toUtc();
      final valid = DailyListSnapshot(
        localDate: '2020-01-01',
        papers: const [],
        canSelect: true,
        expiresAt: now.add(const Duration(hours: 1)),
      );
      final expired = DailyListSnapshot(
        localDate: '2099-01-01',
        papers: const [],
        canSelect: true,
        expiresAt: now.subtract(const Duration(seconds: 1)),
      );
      expect(valid.canSelect, isTrue);
      expect(expired.canSelect, isFalse);
      expect(expired.selectionMessage, contains('24-hour'));
      for (final actor in ['user', 'llm']) {
        final finalized = DailyListSnapshot(
          localDate: '2020-01-01',
          papers: const [],
          canSelect: true,
          finalizedBy: actor,
          expiresAt: now.add(const Duration(hours: 1)),
        );
        expect(finalized.canSelect, isFalse);
      }
    },
  );
}
