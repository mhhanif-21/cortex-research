// Menyimpan copy statis bab User guide dan GuideArticle dari board.
// Konten panduan tidak memerlukan backend dan dipakai layar panduan langsung.

/// Menyimpan satu bagian dalam artikel panduan pengguna.
class HelpGuideSection {
  /// Membuat bagian panduan dengan judul, isi, dan catatan opsional.
  const HelpGuideSection({required this.title, required this.body, this.note});

  final String title;
  final String body;
  final String? note;
}

/// Menyimpan satu bab panduan pengguna beserta isi artikelnya.
class HelpGuideChapter {
  /// Membuat bab panduan dengan nomor, judul, ringkasan, dan bagian isi.
  const HelpGuideChapter({
    required this.number,
    required this.title,
    required this.summary,
    required this.intro,
    required this.sections,
  });

  final int number;
  final String title;
  final String summary;
  final String intro;
  final List<HelpGuideSection> sections;
}

/// Menyediakan daftar bab panduan pengguna dari copy board yang disetujui.
abstract final class HelpGuide {
  static const chapters = <HelpGuideChapter>[
    HelpGuideChapter(
      number: 1,
      title: 'Getting started',
      summary: 'Sign in, pick your topics and set a daily time',
      intro:
          'Cortex Research sends a short list of papers every day. '
          'A few quick choices make the list yours.',
      sections: <HelpGuideSection>[
        HelpGuideSection(
          title: 'Sign in',
          body:
              'Use your email address and password. Your session stays on this '
              'device until you sign out.',
        ),
        HelpGuideSection(
          title: 'Pick your topics',
          body:
              'Choose the subcategories you care about. '
              'The daily list is drawn from them.',
        ),
        HelpGuideSection(
          title: 'Set a daily time',
          body:
              'Choose when the list is ready. '
              'You can change the time later in Settings.',
        ),
      ],
    ),
    HelpGuideChapter(
      number: 2,
      title: 'Your daily list',
      summary: 'How the 10 offered papers work',
      intro: 'Every day the app offers ten papers chosen from your topics.',
      sections: <HelpGuideSection>[
        HelpGuideSection(
          title: 'Ten at a time',
          body:
              'The list offers ten papers. '
              'AI selects them from the topics you picked.',
        ),
        HelpGuideSection(
          title: 'Nothing is lost',
          body:
              'Papers you did not choose are marked Skipped by AI. '
              'You can still generate a report for any of them.',
        ),
      ],
    ),
    HelpGuideChapter(
      number: 3,
      title: 'Choosing papers',
      summary: 'Select, reject, defer and rate',
      intro: 'Each paper in the list waits for one decision from you.',
      sections: <HelpGuideSection>[
        HelpGuideSection(
          title: 'Select',
          body: 'Accept a paper to generate a report for it.',
        ),
        HelpGuideSection(
          title: 'Reject',
          body: 'Remove a paper so it is not offered again in the same list.',
        ),
        HelpGuideSection(
          title: 'Defer',
          body: 'Keep a paper for later without deciding now.',
        ),
        HelpGuideSection(
          title: 'Rate',
          body: 'Rate a finished report to improve the papers you are offered.',
        ),
      ],
    ),
    HelpGuideChapter(
      number: 4,
      title: 'Report formats',
      summary: 'The five formats and when to use each',
      intro:
          "A format decides how the AI writes a report about a paper. You pick "
          "one when you generate, and your default comes from Settings. Every "
          "format is written from the paper's HTML source.",
      sections: <HelpGuideSection>[
        HelpGuideSection(
          title: 'Source Readthrough',
          body: 'Walks through the paper section by section.',
          note: 'Good for: When you want to follow the paper itself',
        ),
        HelpGuideSection(
          title: 'Prose Summary',
          body: 'A short narrative of the paper.',
          note: 'Good for: A quick read',
        ),
        HelpGuideSection(
          title: 'Aspect Matrix',
          body: 'The paper compared across key aspects.',
          note: 'Good for: Comparing it with others you read',
        ),
        HelpGuideSection(
          title: 'Number Facts',
          body: 'Key numbers and results in one place.',
          note: 'Good for: Checking claims and results',
        ),
        HelpGuideSection(
          title: 'Critical Review',
          body: 'Strengths, weaknesses and open questions.',
          note: 'Good for: Deciding whether to trust it',
        ),
        HelpGuideSection(
          title: 'Try another format later',
          body:
              'Open a report in Library, tap the three dots, then Generate '
              'another format. The new report sits next to the first.',
        ),
      ],
    ),
    HelpGuideChapter(
      number: 5,
      title: 'Following a report',
      summary: 'Queue, extraction and AI analysis in Activity',
      intro:
          'A report moves through a few steps before it is ready to read '
          'in Activity.',
      sections: <HelpGuideSection>[
        HelpGuideSection(
          title: 'Queue',
          body: 'Your request waits for a worker before work starts.',
        ),
        HelpGuideSection(
          title: 'Extraction',
          body: "The worker reads the paper's HTML source.",
        ),
        HelpGuideSection(
          title: 'AI analysis',
          body: 'The AI writes the report in the format you picked.',
        ),
        HelpGuideSection(
          title: 'When it fails',
          body: 'Open Activity and retry. Nothing is lost.',
        ),
      ],
    ),
    HelpGuideChapter(
      number: 6,
      title: 'Reading in Reader',
      summary: 'Contents, appearance and formats',
      intro:
          'Reader shows one report at a time with controls built for reading.',
      sections: <HelpGuideSection>[
        HelpGuideSection(
          title: 'Contents',
          body: 'Jump to any section from the contents list.',
        ),
        HelpGuideSection(
          title: 'Appearance',
          body: 'Change the text size and reading width to suit you.',
        ),
        HelpGuideSection(
          title: 'Formats',
          body:
              'Switch to another format of the same paper without leaving '
              'Reader.',
        ),
      ],
    ),
    HelpGuideChapter(
      number: 7,
      title: 'Library and ratings',
      summary: 'Search, filter and rate your reports',
      intro: 'Library keeps every report you have generated.',
      sections: <HelpGuideSection>[
        HelpGuideSection(
          title: 'Search and filter',
          body: 'Find a report by title, paper or format.',
        ),
        HelpGuideSection(
          title: 'Ratings',
          body: 'Rate a report so future suggestions improve.',
        ),
        HelpGuideSection(
          title: 'Generate another format',
          body: 'Open a report, tap the three dots, then pick another format.',
        ),
      ],
    ),
    HelpGuideChapter(
      number: 8,
      title: 'Adding a paper',
      summary: 'By arXiv ID, link or category',
      intro: "You can add a paper that is not in today's list.",
      sections: <HelpGuideSection>[
        HelpGuideSection(
          title: 'Link, ID or DOI',
          body: 'Paste an arXiv link, arXiv ID or DOI in Add paper.',
        ),
        HelpGuideSection(
          title: 'Browse category',
          body: 'Or browse a category and pick a paper from it.',
        ),
        HelpGuideSection(
          title: 'Availability',
          body:
              'Only papers with an arXiv HTML source can be turned into '
              'a report.',
        ),
      ],
    ),
    HelpGuideChapter(
      number: 9,
      title: 'Settings and categories',
      summary: 'Daily time, topics, notifications',
      intro:
          'Settings holds the choices that shape your daily list and reports.',
      sections: <HelpGuideSection>[
        HelpGuideSection(
          title: 'Daily time',
          body: 'Set when the list arrives.',
        ),
        HelpGuideSection(title: 'Topics', body: 'Add or remove subcategories.'),
        HelpGuideSection(
          title: 'Notifications',
          body: 'Choose which reminders you receive.',
        ),
        HelpGuideSection(
          title: 'Appearance',
          body: 'Pick a colour theme, font and text size.',
        ),
      ],
    ),
    HelpGuideChapter(
      number: 10,
      title: 'When something goes wrong',
      summary: 'Failed reports, offline and sign-in',
      intro: 'Most problems have a clear next step.',
      sections: <HelpGuideSection>[
        HelpGuideSection(
          title: 'Failed reports',
          body: 'Open Activity and retry the report. Nothing is lost.',
        ),
        HelpGuideSection(
          title: 'Offline',
          body:
              'The app shows what is saved on this phone until the connection '
              'returns.',
        ),
        HelpGuideSection(
          title: 'Sign-in',
          body:
              'If your session ends, sign in again with your email and '
              'password.',
        ),
      ],
    ),
  ];

  /// Mengembalikan bab panduan sesuai nomor, atau bab pertama bila tak ada.
  static HelpGuideChapter chapter(int number) {
    for (final entry in chapters) {
      if (entry.number == number) return entry;
    }
    return chapters.first;
  }
}
