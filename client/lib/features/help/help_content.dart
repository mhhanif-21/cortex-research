// Menyimpan copy statis HelpHome, FAQ, About, dan kebijakan privasi.
// Konten di sini tidak memerlukan backend dan dipakai langsung oleh layar Help.

/// Menyimpan satu entri FAQ dengan kategori, pertanyaan, dan jawaban nyata.
class HelpFaqEntry {
  /// Membuat entri FAQ dengan kategori, pertanyaan, dan jawaban.
  const HelpFaqEntry({
    required this.category,
    required this.question,
    required this.answer,
  });

  final String category;
  final String question;
  final String answer;
}

/// Menyimpan satu bagian teks dengan judul dan isi paragraf.
class HelpTextSection {
  /// Membuat bagian teks dengan judul dan isi paragrafnya.
  const HelpTextSection({required this.title, required this.body});

  final String title;
  final String body;
}

/// Menyimpan satu baris informasi dengan judul dan penjelasan singkat.
class HelpInfoItem {
  /// Membuat baris informasi dengan judul dan penjelasan singkat.
  const HelpInfoItem({required this.title, required this.subtitle});

  final String title;
  final String subtitle;
}

/// Menyediakan copy statis HelpHome, FAQ, About, dan privasi.
abstract final class HelpContent {
  // Copy halaman HelpHome.

  static const quickHelpTitle = 'A report failed?';
  static const quickHelpSubtitle = 'Retry it from Activity. Nothing is lost.';

  static const learnItems = <HelpInfoItem>[
    HelpInfoItem(title: 'User guide', subtitle: '10 chapters'),
    HelpInfoItem(
      title: 'Quick tour',
      subtitle: 'A short walkthrough of the app',
    ),
  ];

  static const answerItems = <HelpInfoItem>[
    HelpInfoItem(
      title: 'Frequently asked questions',
      subtitle: 'Daily list, reports, adding papers',
    ),
  ];

  // Copy halaman About.

  static const aboutName = 'Cortex Research';
  static const aboutVersion = 'Version 1.0.0 (build 1)';
  static const aboutNote =
      "Papers come from arXiv. Reports are written by AI from each paper's "
      'HTML source and can contain mistakes, so check important details '
      'against the paper.';
  static const aboutFooter =
      'Thank you to arXiv for use of its open access interoperability.';

  // Copy halaman Privacy policy.

  static const privacyUpdated = 'Last updated 15 Oct 2026';
  static const privacyIntro =
      'This page explains what Cortex Research keeps about you and why. '
      'It is written in plain language.';

  static const privacySections = <HelpTextSection>[
    HelpTextSection(
      title: '1. What we keep',
      body:
          'Your email address so you can sign in, the papers you choose, '
          'reject and rate, and the reports made for you.',
    ),
    HelpTextSection(
      title: '2. How reports are made',
      body:
          'To write a report, the text of a public arXiv paper is sent to an '
          'AI service together with the format you picked. Your email address '
          'and ratings are not part of that request.',
    ),
    HelpTextSection(
      title: '3. Who can see your data',
      body:
          'Only you, and the people who run your workspace. '
          'We do not sell your data.',
    ),
    HelpTextSection(
      title: '4. Your choices',
      body:
          'For questions about your account or stored data, contact the '
          'person who manages your workspace.',
    ),
  ];

  // Copy FAQ.

  static const faqEntries = <HelpFaqEntry>[
    HelpFaqEntry(
      category: 'Daily list',
      question: 'What happens when the list closes?',
      answer:
          'AI selects papers for you from the list. The ones you did not choose '
          'are marked Skipped by AI. You can still generate a report for any of '
          'them.',
    ),
    HelpFaqEntry(
      category: 'Daily list',
      question: 'How many papers can I choose?',
      answer:
          'The daily list offers ten papers. You can choose, reject or defer '
          'as many of them as you like.',
    ),
    HelpFaqEntry(
      category: 'Daily list',
      question: 'Can I change my daily time?',
      answer:
          'Yes. Change the daily time in Settings and your next list uses the '
          'new time.',
    ),
    HelpFaqEntry(
      category: 'Reports',
      question: 'Why did my report fail?',
      answer:
          "The paper's source may be missing or the AI service may be busy. "
          'Open Activity and retry; nothing is lost.',
    ),
    HelpFaqEntry(
      category: 'Reports',
      question: 'Can I get another format of the same paper?',
      answer:
          'Yes. Open the report in Library, tap the three dots, then generate '
          'another format.',
    ),
    HelpFaqEntry(
      category: 'Reports',
      question: "Why can't I add some papers?",
      answer:
          'Only papers with an arXiv HTML source can be turned into a report.',
    ),
  ];

  /// Mengembalikan entri FAQ yang cocok dengan kueri pencarian pengguna.
  static List<HelpFaqEntry> searchFaq(String query) {
    final normalized = query.trim().toLowerCase();
    if (normalized.isEmpty) return faqEntries;
    return faqEntries
        .where(
          (entry) =>
              entry.category.toLowerCase().contains(normalized) ||
              entry.question.toLowerCase().contains(normalized) ||
              entry.answer.toLowerCase().contains(normalized),
        )
        .toList(growable: false);
  }
}
