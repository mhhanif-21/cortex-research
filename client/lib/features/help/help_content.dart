// Menyimpan copy statis HelpHome, FAQ, About, privasi, dan feedback.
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

  static const contactItems = <HelpInfoItem>[
    HelpInfoItem(title: 'Send feedback', subtitle: 'Ideas and problems'),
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
          'You can export your data or delete your account at any time from '
          'Privacy and data.',
    ),
  ];

  // Copy halaman Privacy and data.

  static const privacyKeeps = <HelpInfoItem>[
    HelpInfoItem(
      title: 'Your account',
      subtitle: 'Your email address and sign-in.',
    ),
    HelpInfoItem(
      title: 'Your activity',
      subtitle: 'Papers you choose, reject and rate.',
    ),
    HelpInfoItem(
      title: 'Your reports',
      subtitle: 'Every report generated for you.',
    ),
  ];

  static const privacyDiagnostics = <HelpInfoItem>[
    HelpInfoItem(
      title: 'Send crash reports',
      subtitle: 'Helps us fix problems. Contains no papers or reports.',
    ),
    HelpInfoItem(
      title: 'Share anonymous usage',
      subtitle: 'Which screens are used, never what you read.',
    ),
  ];

  // Copy halaman Delete account.

  static const deleteAccountTitle = 'Delete your account?';
  static const deleteAccountBody =
      'This removes your account, your picks and ratings, and all your '
      'reports. It cannot be undone. Export your data first if you want a copy.';
  static const deleteAccountConfirmLabel = 'Type DELETE to confirm';
  static const deleteAccountConfirmationWord = 'DELETE';

  // Copy halaman feedback dan report problem.

  static const feedbackTitle = 'Send feedback';
  static const feedbackSubtitle = 'Tell us what to fix or add';
  static const feedbackFieldLabel = 'What happened?';
  static const feedbackMaxLength = 1000;
  static const feedbackSentTitle = 'Thanks, we got it';
  static const feedbackSentBody =
      'Your note helps us decide what to fix next. '
      'If it needs an answer, we will write to you.';
  static const reportProblemTitle = 'Report a problem';
  static const reportProblemSubtitle =
      'Tell us what looks wrong. We read every report.';
  static const reportProblemSentTitle = 'Report sent';
  static const reportProblemSentBody =
      'Thanks. We will look at this report. '
      'If we need more detail we will reach out by email.';

  static const reportProblemReasons = <String>[
    'Something is wrong or made up',
    'Something important is missing',
    'A table or figure looks broken',
    'Hard to read or in the wrong language',
    'Something else',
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
