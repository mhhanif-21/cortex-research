// Memverifikasi tampilan Help statis dan tidak adanya aksi yang belum tersedia.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/theme/app_theme.dart';
import 'package:cortex_research_client/features/help/help_about_screen.dart';
import 'package:cortex_research_client/features/help/help_article_screen.dart';
import 'package:cortex_research_client/features/help/help_faq_screen.dart';
import 'package:cortex_research_client/features/help/help_guide_screen.dart';
import 'package:cortex_research_client/features/help/help_home_screen.dart';
import 'package:cortex_research_client/features/help/help_privacy_policy_screen.dart';

import 'support/theme_conformance.dart';

const _staticScreens = <Widget>[
  HelpHomeScreen(),
  UserGuideScreen(),
  GuideArticleScreen(),
  FaqScreen(),
  AboutScreen(),
  PrivacyPolicyScreen(),
];

void main() {
  testWidgets('static help screens render across all theme combinations', (
    tester,
  ) async {
    for (final screen in _staticScreens) {
      await pumpForAllThemes(tester, (_) => screen);
    }
  });

  testWidgets('help home links only to available static destinations', (
    tester,
  ) async {
    final opened = <String>[];
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.dark,
        home: HelpHomeScreen(
          onOpenGuide: () => opened.add('guide'),
          onOpenFaq: () => opened.add('faq'),
          onOpenAbout: () => opened.add('about'),
          onOpenPrivacy: () => opened.add('privacy'),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('A report failed?'), findsOneWidget);
    expect(find.text('Frequently asked questions'), findsOneWidget);
    for (final unavailableAction in <String>[
      'Send feedback',
      'Report a problem',
      'Privacy and data',
    ]) {
      expect(find.text(unavailableAction), findsNothing);
    }

    await tester.tap(find.text('User guide').first);
    await tester.tap(find.text('Frequently asked questions').first);
    await tester.tap(find.text('About').first);
    expect(opened, <String>['guide', 'faq', 'about']);
  });

  testWidgets('privacy policy does not claim unavailable account actions', (
    tester,
  ) async {
    await tester.pumpWidget(const MaterialApp(home: PrivacyPolicyScreen()));
    await tester.pumpAndSettle();

    expect(find.textContaining('export your data'), findsNothing);
    expect(find.textContaining('delete your account'), findsNothing);
    expect(find.textContaining('manages your workspace'), findsOneWidget);
  });
}
