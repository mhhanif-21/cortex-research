// Memverifikasi komponen UI bersama pada perilaku dan enam kombinasi tema.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/theme/app_theme.dart';
import 'package:cortex_research_client/core/ui/app_controls.dart';
import 'package:cortex_research_client/core/ui/app_fields.dart';
import 'package:cortex_research_client/core/ui/app_overlays.dart';
import 'package:cortex_research_client/core/ui/app_rows.dart';
import 'package:cortex_research_client/core/ui/app_state_views.dart';
import 'support/theme_conformance.dart';

Widget _host(Widget child) => MaterialApp(
  theme: AppTheme.light,
  home: Scaffold(body: SingleChildScrollView(child: child)),
);

void main() {
  testWidgets('primary button invokes callback and disables while loading', (
    tester,
  ) async {
    var taps = 0;
    await tester.pumpWidget(
      _host(
        Column(
          children: <Widget>[
            AppPrimaryButton(label: 'Generate', onPressed: () => taps++),
            AppPrimaryButton(
              label: 'Loading',
              loading: true,
              onPressed: () => taps++,
            ),
            const AppPrimaryButton(label: 'Disabled'),
          ],
        ),
      ),
    );

    await tester.tap(find.text('Generate'));
    await tester.pump();
    expect(taps, 1);

    await tester.tap(find.text('Loading'));
    await tester.tap(find.text('Disabled'));
    await tester.pump();
    expect(taps, 1);
  });

  testWidgets('chips and segmented control report selection', (tester) async {
    var chipTaps = 0;
    var selection = <String>{'prose'};
    await tester.pumpWidget(
      _host(
        StatefulBuilder(
          builder: (context, setState) => Column(
            children: <Widget>[
              AppChip(
                label: 'Filter',
                tone: AppChipTone.filter,
                selected: true,
                onTap: () => chipTaps++,
              ),
              AppSegmentedControl<String>(
                segments: const <ButtonSegment<String>>[
                  ButtonSegment<String>(value: 'prose', label: Text('Prose')),
                  ButtonSegment<String>(value: 'matrix', label: Text('Matrix')),
                ],
                selected: selection,
                onSelectionChanged: (value) =>
                    setState(() => selection = value),
              ),
            ],
          ),
        ),
      ),
    );

    await tester.tap(find.text('Filter'));
    expect(chipTaps, 1);
    await tester.tap(find.text('Matrix'));
    await tester.pumpAndSettle();
    expect(selection, <String>{'matrix'});
  });

  testWidgets('chips constrain long labels and grow for large text', (
    tester,
  ) async {
    const label = 'Electrical Engineering and Systems Science';
    for (final tone in AppChipTone.values) {
      for (final scale in [1.0, 1.3, 2.0, 3.0]) {
        await tester.pumpWidget(
          _host(
            MediaQuery(
              data: MediaQueryData(textScaler: TextScaler.linear(scale)),
              child: Center(
                child: SizedBox(
                  width: 228,
                  child: Wrap(
                    children: [
                      AppChip(
                        label: label,
                        tone: tone,
                        dotColor: AppTheme.light.colorScheme.primary,
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        );
        final chipSize = tester.getSize(find.byType(AppChip));
        final text = tester.widget<Text>(find.text(label));
        expect(chipSize.width, lessThanOrEqualTo(228));
        expect(
          tester.getSize(find.text(label)).height,
          lessThanOrEqualTo(chipSize.height - 2),
        );
        expect(text.maxLines, 1);
        expect(text.overflow, TextOverflow.ellipsis);
        expect(tester.takeException(), isNull, reason: '$tone scale=$scale');
      }
    }
  });

  testWidgets('sheet opens and closes through the close button', (
    tester,
  ) async {
    await tester.pumpWidget(
      _host(
        Builder(
          builder: (context) => AppPrimaryButton(
            label: 'Open sheet',
            onPressed: () => showAppSheet<void>(
              context,
              title: 'Sort by',
              builder: (_) => const Text('Newest'),
            ),
          ),
        ),
      ),
    );

    await tester.tap(find.text('Open sheet'));
    await tester.pumpAndSettle();
    expect(find.text('Sort by'), findsOneWidget);
    expect(find.text('Newest'), findsOneWidget);

    await tester.tap(find.byTooltip('Close'));
    await tester.pumpAndSettle();
    expect(find.text('Newest'), findsNothing);
  });

  testWidgets('confirm dialog returns cancel and confirm decisions', (
    tester,
  ) async {
    final results = <bool>[];
    await tester.pumpWidget(
      _host(
        Builder(
          builder: (context) => Column(
            children: <Widget>[
              AppPrimaryButton(
                label: 'Cancel case',
                onPressed: () async => results.add(
                  await showAppConfirmDialog(
                    context,
                    title: 'Delete this report?',
                    message: 'This cannot be undone.',
                    destructive: true,
                    confirmLabel: 'Delete',
                  ),
                ),
              ),
              AppPrimaryButton(
                label: 'Confirm case',
                onPressed: () async => results.add(
                  await showAppConfirmDialog(
                    context,
                    title: 'Delete this report?',
                    message: 'This cannot be undone.',
                    destructive: true,
                    confirmLabel: 'Delete',
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );

    await tester.tap(find.text('Cancel case'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();
    expect(results.last, isFalse);

    await tester.tap(find.text('Confirm case'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Delete'));
    await tester.pumpAndSettle();
    expect(results.last, isTrue);
  });

  testWidgets('list row, empty state, and status banner expose actions', (
    tester,
  ) async {
    var rowTaps = 0;
    var emptyTaps = 0;
    await tester.pumpWidget(
      _host(
        Column(
          children: <Widget>[
            AppListRow(
              title: 'Routing Sparse Attention',
              subtitle: 'M. Putri, J. Okafor',
              meta: const AppChip(label: 'cs.IR'),
              onTap: () => rowTaps++,
            ),
            AppEmptyState(
              icon: Icons.inbox_outlined,
              title: 'No reports yet',
              message: 'Pick papers from today.',
              actionLabel: 'See offers',
              onAction: () => emptyTaps++,
            ),
            const AppStatusBanner(
              message: 'Saved',
              tone: AppStatusTone.success,
            ),
            const AppProgressSteps(
              steps: <String>['Queued', 'Fetching', 'Analysis'],
              currentIndex: 1,
            ),
          ],
        ),
      ),
    );

    await tester.tap(find.text('Routing Sparse Attention'));
    await tester.tap(find.text('See offers'));
    expect(rowTaps, 1);
    expect(emptyTaps, 1);
    expect(find.text('Saved'), findsOneWidget);
    expect(find.textContaining('2 of 3'), findsOneWidget);
  });

  testWidgets('skeleton list renders without animation', (tester) async {
    await tester.pumpWidget(_host(const AppSkeletonList(rows: 3)));
    expect(find.byKey(const ValueKey('app-skeleton-list')), findsOneWidget);
    expect(find.byType(AppSkeleton), findsNWidgets(3));
  });

  testWidgets('offline banner shows saved-data message', (tester) async {
    await tester.pumpWidget(_host(const AppOfflineBanner()));
    expect(find.byKey(const ValueKey('app-offline-banner')), findsOneWidget);
    expect(find.textContaining('offline'), findsOneWidget);
  });

  testWidgets('shared kit renders on all six theme combinations', (
    tester,
  ) async {
    await pumpForAllThemes(
      tester,
      (context) => Scaffold(
        backgroundColor: context.appThemeTokens.background,
        body: SingleChildScrollView(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              AppPrimaryButton(label: 'Primary', onPressed: () {}),
              const SizedBox(height: 8),
              AppPrimaryButton(
                label: 'Secondary',
                tone: AppButtonTone.secondary,
                onPressed: () {},
              ),
              const SizedBox(height: 8),
              AppPrimaryButton(
                label: 'Danger',
                tone: AppButtonTone.danger,
                onPressed: () {},
              ),
              const SizedBox(height: 8),
              const AppChip(label: 'cs.IR'),
              const SizedBox(height: 8),
              const AppSegmentedControl<String>(
                segments: <ButtonSegment<String>>[
                  ButtonSegment<String>(value: 'a', label: Text('A')),
                ],
                selected: <String>{'a'},
                onSelectionChanged: null,
              ),
              const SizedBox(height: 8),
              AppTextField(
                label: 'Email',
                controller: TextEditingController(text: 'a@b.co'),
              ),
              const SizedBox(height: 8),
              AppListRow(
                title: 'Library row',
                subtitle: 'Metadata',
                trailing: const Icon(Icons.chevron_right),
                onTap: () {},
              ),
              const AppEmptyState(
                icon: Icons.inbox_outlined,
                title: 'Empty',
                message: 'Nothing here.',
              ),
              const AppSkeleton(height: 48),
            ],
          ),
        ),
      ),
    );
  });
}
