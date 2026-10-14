// Fixture deterministik untuk pengujian klien; tidak dikompilasi ke paket produksi.

import 'package:cortex_research_client/features/library/library_models.dart';
import 'package:cortex_research_client/features/pending/pending_models.dart';
import 'package:cortex_research_client/features/reader/reader_models.dart';
import 'package:cortex_research_client/features/today/today_models.dart';

class TodayFixtures {
  static const firstPaperId = '11111111-1111-1111-1111-111111111111';
  static const secondPaperId = '22222222-2222-2222-2222-222222222222';

  static List<DailyPaper> papers() {
    return const <DailyPaper>[
      DailyPaper(
        id: firstPaperId,
        title: 'Reliable Retrieval for Small Research Teams',
        authors: 'A. Rahman, B. Lee',
        topic: 'Retrieval-augmented generation',
        abstractSnippet:
            'A practical study of retrieval quality and evidence coverage.',
        category: 'machine-learning',
        sourceUrl: 'https://arxiv.org/abs/2501.00001',
      ),
      DailyPaper(
        id: secondPaperId,
        title: 'Evaluating Agentic Workflows with Safe Checkpoints',
        authors: 'C. Sari, D. Smith',
        topic: 'Agentic systems',
        abstractSnippet:
            'A benchmark for bounded tool use, lineage, and recovery.',
        category: 'artificial-intelligence',
        sourceUrl: 'https://arxiv.org/abs/2501.00002',
        status: PaperStatus.accepted,
      ),
    ];
  }
}

class LibraryFixtures {
  static List<LibraryReport> reports() {
    return <LibraryReport>[
      LibraryReport(
        id: 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
        title: 'Reliable Retrieval for Small Research Teams',
        authors: 'A. Rahman, B. Lee',
        summary:
            'Retrieval quality and evidence coverage for practical research workflows.',
        category: 'machine-learning',
        relevanceTags: <String>{'retrieval', 'evidence'},
        contributionType: 'method',
        publishedAtUtc: DateTime.utc(2026, 8, 17),
        rating: 9,
        pipelineVersion: 'prose_summary_v1',
      ),
      LibraryReport(
        id: 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb',
        title: 'Safe Checkpoints for Agentic Systems',
        authors: 'C. Sari, D. Smith',
        summary: 'A benchmark for bounded tool use and recovery.',
        category: 'artificial-intelligence',
        relevanceTags: <String>{'agents', 'safety'},
        contributionType: 'benchmark',
        publishedAtUtc: DateTime.utc(2026, 8, 10),
        rating: 7,
        pipelineVersion: 'aspect_matrix_v1',
      ),
      LibraryReport(
        id: 'cccccccc-cccc-cccc-cccc-cccccccccccc',
        title: 'Offline Evaluation Notes',
        authors: 'D. Wijaya',
        summary: 'A dataset and protocol for offline evaluation.',
        category: 'machine-learning',
        relevanceTags: <String>{'evaluation', 'evidence'},
        contributionType: 'dataset',
        publishedAtUtc: DateTime.utc(2026, 7, 20),
        rating: null,
        pipelineVersion: 'prose_summary_v1',
      ),
    ];
  }
}

class ReaderFixtures {
  static const reportId = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa';

  static List<ReaderReport> reports() => <ReaderReport>[
    ReaderReport(
      id: reportId,
      title: 'Reliable Retrieval for Small Research Teams',
      authors: 'A. Rahman, B. Lee',
      markdown: '''## Ringkasan

Sistem retrieval ini meningkatkan cakupan evidence untuk workflow riset.

### Metode

- Menggunakan retrieval berbasis evidence.
- Menjaga hubungan klaim dan sumber.

| Metrik | Nilai |
| --- | --- |
| Coverage | 0.91 |
| Precision | 0.88 |

```python
print("copy only")
```

![Arsitektur retrieval](figure-1)
''',
      sourceUri: 'https://arxiv.org/abs/2502.07071',
      pdfUri: 'https://arxiv.org/pdf/2502.07071',
      evidence: <ReaderEvidence>[
        ReaderEvidence(
          id: 'evidence-001',
          sourceId: 'arxiv:2502.07071v3',
          quote: 'Evidence coverage is measured over retrieved claims.',
          relation: ReaderRelation.supports,
        ),
        ReaderEvidence(
          id: 'evidence-missing',
          sourceId: 'private://expired/source-span',
          quote: '',
          relation: ReaderRelation.context,
          available: false,
        ),
      ],
      figures: <ReaderFigure>[
        ReaderFigure(
          id: 'figure-1',
          caption: 'Arsitektur retrieval dan evidence mapping.',
        ),
        ReaderFigure(
          id: 'figure-missing',
          caption: 'Figure yang belum tersedia.',
          available: false,
        ),
      ],
      rating: 9,
    ),
  ];
}

class PendingFixtures {
  static List<PendingPaper> papers() {
    final fixtures = TodayFixtures.papers();
    return <PendingPaper>[
      PendingPaper(
        paper: fixtures.first.copyWith(status: PaperStatus.deferred),
        deferredAtUtc: DateTime.utc(2026, 8, 17, 2),
      ),
    ];
  }
}
