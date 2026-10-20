// Memverifikasi layar Help pada enam kombinasi tema, navigasi, dan state jujur.
// Skenario mencakup konten statis, FAQ, privasi, feedback, dan report problem.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/theme/app_theme.dart';
import 'package:cortex_research_client/features/help/account_data_port.dart';
import 'package:cortex_research_client/features/help/feedback_port.dart';
import 'package:cortex_research_client/features/help/help_about_screen.dart';
import 'package:cortex_research_client/features/help/help_article_screen.dart';
import 'package:cortex_research_client/features/help/help_delete_account_screen.dart';
import 'package:cortex_research_client/features/help/help_faq_screen.dart';
import 'package:cortex_research_client/features/help/help_guide_screen.dart';
import 'package:cortex_research_client/features/help/help_home_screen.dart';
import 'package:cortex_research_client/features/help/help_privacy_data_screen.dart';
import 'package:cortex_research_client/features/help/help_privacy_policy_screen.dart';
import 'package:cortex_research_client/features/help/help_report_problem_screen.dart';
import 'package:cortex_research_client/features/help/help_send_feedback_screen.dart';

import 'support/theme_conformance.dart';

const _staticScreens = <String, Widget>{
  'home': HelpHomeScreen(),
  'guide': UserGuideScreen(),
  'article': GuideArticleScreen(),
  'faq': FaqScreen(),
  'about': AboutScreen(),
  'privacy': PrivacyPolicyScreen(),
};

void main() {
  testWidgets('static help screens render on all six theme combinations', (
    tester,
  ) async {
    for (final screen in _staticScreens.values) {
      await pumpForAllThemes(tester, (_) => screen);
    }
  });

  testWidgets('help screens at text scale 1.3 do not overflow', (tester) async {
    for (final screen in _staticScreens.values) {
      await pumpForAllThemes(tester, (_) => screen, textScale: 1.3);
    }
  });

  testWidgets('help home shows approved copy and fires navigation callbacks', (
    tester,
  ) async {
    final opened = <String>[];
    await _pump(
      tester,
      HelpHomeScreen(
        onOpenGuide: () => opened.add('guide'),
        onOpenFaq: () => opened.add('faq'),
        onOpenFeedback: () => opened.add('feedback'),
        onOpenAbout: () => opened.add('about'),
        onOpenPrivacy: () => opened.add('privacy'),
        onOpenReportProblem: () => opened.add('report'),
        onOpenData: () => opened.add('data'),
      ),
    );

    expect(find.text('A report failed?'), findsOneWidget);
    expect(
      find.text('Retry it from Activity. Nothing is lost.'),
      findsOneWidget,
    );
    expect(find.text('Frequently asked questions'), findsOneWidget);

    await _tap(tester, 'User guide');
    await _tap(tester, 'Frequently asked questions');
    await _tap(tester, 'Send feedback');
    await _tap(tester, 'Report a problem');
    await _tap(tester, 'About');
    expect(
      opened,
      containsAll(<String>['guide', 'faq', 'feedback', 'report', 'about']),
    );
  });

  testWidgets('help search filters rows without a backend', (tester) async {
    await _pump(tester, const HelpHomeScreen());
    await tester.enterText(find.byType(TextField).first, 'feedback');
    await tester.pumpAndSettle();

    expect(find.text('Send feedback'), findsOneWidget);
    expect(find.text('User guide'), findsNothing);
  });

  testWidgets('faq search narrows to the matching question', (tester) async {
    await _pump(tester, const FaqScreen(), size: const Size(390, 1400));
    expect(find.text('Why did my report fail?'), findsOneWidget);

    await tester.enterText(find.byType(TextField).first, 'daily time');
    await tester.pumpAndSettle();

    expect(find.text('Can I change my daily time?'), findsOneWidget);
    expect(find.text('Why did my report fail?'), findsNothing);
  });

  testWidgets('faq expands an answer and shows board copy', (tester) async {
    await _pump(tester, const FaqScreen(), size: const Size(390, 1400));
    expect(find.textContaining('AI selects papers for you'), findsOneWidget);

    await tester.tap(find.text('How many papers can I choose?'));
    await tester.pumpAndSettle();
    expect(find.textContaining('offers ten papers'), findsOneWidget);
  });

  testWidgets('user guide opens the selected chapter', (tester) async {
    final opened = <int>[];
    await _pump(
      tester,
      UserGuideScreen(onOpenArticle: opened.add),
      size: const Size(390, 1200),
    );
    await _tap(tester, 'Report formats');
    expect(opened, <int>[4]);
  });

  testWidgets('guide article shows chapter copy and navigation', (
    tester,
  ) async {
    final opened = <int>[];
    await _pump(
      tester,
      GuideArticleScreen(onOpenChapter: opened.add),
      size: const Size(390, 1200),
    );
    expect(find.text('Chapter 4 of 10'), findsOneWidget);
    expect(find.text('Source Readthrough'), findsOneWidget);

    await _tap(tester, 'Following a report');
    expect(opened, <int>[5]);
  });

  testWidgets('privacy data unavailable never claims export success', (
    tester,
  ) async {
    await _pump(tester, const PrivacyDataScreen());
    await _tap(tester, 'Export my data');

    expect(find.byKey(const ValueKey('privacy-data-status')), findsOneWidget);
    expect(
      find.text('Account data actions are not available yet.'),
      findsOneWidget,
    );
  });

  testWidgets('delete account unavailable is non-destructive and honest', (
    tester,
  ) async {
    final port = _RecordingAccountDataPort();
    await _pump(tester, DeleteAccountConfirmScreen(port: port));

    await tester.tap(find.byKey(const ValueKey('delete-account-confirm')));
    await tester.pumpAndSettle();
    expect(port.deleteCalls, 0);

    await tester.enterText(find.byType(TextField).first, 'DELETE');
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('delete-account-confirm')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Delete account').last);
    await tester.pumpAndSettle();

    expect(port.deleteCalls, 1);
    expect(port.lastConfirmation, 'DELETE');
    expect(find.byKey(const ValueKey('delete-account-status')), findsOneWidget);
    expect(find.textContaining('not available yet'), findsOneWidget);
  });

  testWidgets('feedback sent is shown only on real success', (tester) async {
    final port = _FakeFeedbackPort(
      const FeedbackResult(state: FeedbackResultState.sent),
    );
    await _pump(tester, SendFeedbackScreen(port: port));
    await tester.enterText(find.byType(TextField).first, 'Please fix this.');
    await _tap(tester, 'Send feedback');

    expect(find.text('Thanks, we got it'), findsOneWidget);
    expect(port.last?.kind, FeedbackKind.feedback);
  });

  testWidgets('feedback unavailable stays honest without a sent screen', (
    tester,
  ) async {
    final port = _FakeFeedbackPort(
      const FeedbackResult(
        state: FeedbackResultState.unavailable,
        message: 'Feedback is not available yet.',
      ),
    );
    await _pump(tester, SendFeedbackScreen(port: port));
    await tester.enterText(find.byType(TextField).first, 'Something is off.');
    await _tap(tester, 'Send feedback');

    expect(find.text('Thanks, we got it'), findsNothing);
    expect(find.byKey(const ValueKey('feedback-unavailable')), findsOneWidget);
    expect(find.textContaining('not available yet'), findsOneWidget);
  });

  testWidgets('feedback requires a message before calling the port', (
    tester,
  ) async {
    final port = _FakeFeedbackPort(
      const FeedbackResult(state: FeedbackResultState.sent),
    );
    await _pump(tester, SendFeedbackScreen(port: port));
    await _tap(tester, 'Send feedback');

    expect(find.byKey(const ValueKey('feedback-error')), findsOneWidget);
    expect(port.last, isNull);
  });

  testWidgets('report problem sends the selected reason on success', (
    tester,
  ) async {
    final port = _FakeFeedbackPort(
      const FeedbackResult(state: FeedbackResultState.sent),
    );
    await _pump(
      tester,
      ReportProblemScreen(port: port, contextLabel: 'Prose Summary'),
      size: const Size(390, 1400),
    );
    await _tap(tester, 'Send report');

    expect(find.text('Report sent'), findsOneWidget);
    expect(port.last?.kind, FeedbackKind.reportProblem);
    expect(port.last?.message, contains('Something is wrong or made up'));
    expect(port.last?.contextLabel, 'Prose Summary');
  });

  testWidgets('report problem unavailable never shows the sent view', (
    tester,
  ) async {
    final port = _FakeFeedbackPort(
      const FeedbackResult(
        state: FeedbackResultState.unavailable,
        message: 'Report a problem is not available yet.',
      ),
    );
    await _pump(
      tester,
      ReportProblemScreen(port: port),
      size: const Size(390, 1400),
    );
    await _tap(tester, 'Send report');

    expect(find.text('Report sent'), findsNothing);
    expect(
      find.byKey(const ValueKey('report-problem-unavailable')),
      findsOneWidget,
    );
  });
}

/// Memompa widget layar dengan tema gelap dan ukuran permukaan uji.
Future<void> _pump(
  WidgetTester tester,
  Widget child, {
  Size size = const Size(390, 900),
}) async {
  addTearDown(() => tester.binding.setSurfaceSize(null));
  await tester.binding.setSurfaceSize(size);
  await tester.pumpWidget(MaterialApp(theme: AppTheme.dark, home: child));
  await tester.pumpAndSettle();
}

/// Menggulir ke teks lalu menekannya agar aman pada daftar panjang.
Future<void> _tap(WidgetTester tester, String text) async {
  final finder = find.text(text).last;
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

/// Mencatat pemanggilan data akun dan selalu mengembalikan state belum tersedia.
class _RecordingAccountDataPort implements AccountDataPort {
  int exportCalls = 0;
  int deleteCalls = 0;
  String? lastConfirmation;

  static const _unavailable = AccountDataSnapshot(
    state: AccountDataState.unavailable,
    message: 'Account data actions are not available yet.',
  );

  @override
  Future<AccountDataSnapshot> requestExport() async {
    exportCalls += 1;
    return _unavailable;
  }

  @override
  Future<AccountDataSnapshot> deleteAccount({
    required String confirmation,
  }) async {
    deleteCalls += 1;
    lastConfirmation = confirmation;
    return _unavailable;
  }
}

/// Mengembalikan hasil kiriman tetap dan merekam submission terakhir.
class _FakeFeedbackPort implements FeedbackPort {
  _FakeFeedbackPort(this.result);

  final FeedbackResult result;
  FeedbackSubmission? last;

  @override
  Future<FeedbackResult> submit(FeedbackSubmission submission) async {
    last = submission;
    return result;
  }
}
