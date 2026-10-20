// Menyediakan tampilan langkah topics, format, dan notify pada wizard onboarding.
// Seluruh warna dan kontrol memakai komponen serta token tema bersama.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_fields.dart';
import '../../core/ui/app_rows.dart';
import '../../core/ui/app_state_views.dart';
import '../notifications/notification_preference_port.dart';
import '../settings/settings_workflow_models.dart';
import 'onboarding_welcome_models.dart';

/// Menampilkan indikator "Step N of 3" dengan tiga batang progres.
class OnboardingStepIndicator extends StatelessWidget {
  /// Membuat indikator langkah dengan indeks aktif berbasis nol.
  const OnboardingStepIndicator({super.key, required this.currentIndex});

  final int currentIndex;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Column(
      key: const ValueKey('onboarding-step-indicator'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Text(
          'Step ${currentIndex + 1} of 3',
          style: TextStyle(
            fontSize: 13,
            fontWeight: FontWeight.w600,
            color: tokens.inkSoft,
          ),
        ),
        const SizedBox(height: 8),
        Row(
          children: <Widget>[
            for (var index = 0; index < 3; index++) ...<Widget>[
              Expanded(
                child: Container(
                  height: 4,
                  decoration: BoxDecoration(
                    color: index <= currentIndex
                        ? tokens.copper
                        : tokens.surface2,
                    borderRadius: BorderRadius.circular(2),
                  ),
                ),
              ),
              if (index != 2) const SizedBox(width: 6),
            ],
          ],
        ),
      ],
    );
  }
}

/// Menampilkan katalog topik nyata dengan pencarian dan tautan Explore.
class OnboardingTopicsStep extends StatefulWidget {
  /// Membuat langkah topics dari katalog server dan pilihan aktif pengguna.
  const OnboardingTopicsStep({
    super.key,
    required this.groups,
    required this.selectedKeys,
    required this.onToggle,
    required this.onBrowseCategories,
  });

  final List<CategoryCatalogGroup> groups;
  final Set<String> selectedKeys;
  final ValueChanged<String> onToggle;
  final VoidCallback onBrowseCategories;

  @override
  State<OnboardingTopicsStep> createState() => _OnboardingTopicsStepState();
}

/// Menyimpan kueri pencarian topik selama langkah topics ditampilkan.
class _OnboardingTopicsStepState extends State<OnboardingTopicsStep> {
  final TextEditingController _search = TextEditingController();
  String _query = '';

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  /// Menyaring subkategori berdasarkan nama topik atau nama kelompok.
  bool _matches(CategoryCatalogGroup group, CategoryCatalogSubcategory sub) {
    if (_query.isEmpty) return true;
    final haystack = '${sub.name} ${group.name}'.toLowerCase();
    return haystack.contains(_query);
  }

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final groups = <CategoryCatalogGroup>[
      for (final group in widget.groups)
        if (group.subcategories.any((sub) => _matches(group, sub)))
          CategoryCatalogGroup(
            key: group.key,
            name: group.name,
            subcategories: group.subcategories
                .where((sub) => _matches(group, sub))
                .toList(growable: false),
          ),
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 20),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              Text(
                'What do you want to read?',
                style: TextStyle(
                  fontSize: 28,
                  height: 1.15,
                  fontWeight: FontWeight.w700,
                  color: tokens.ink,
                ),
              ),
              const SizedBox(height: 10),
              Text(
                'Pick 1 to $onboardingMaxTopics topics from any field. They decide which papers are offered each day. You can change them in Settings.',
                style: TextStyle(fontSize: 15, height: 1.5, color: tokens.ink2),
              ),
              const SizedBox(height: 16),
              AppSearchField(
                key: const ValueKey('onboarding-topic-search'),
                controller: _search,
                hint: 'Search all topics',
                onChanged: (value) =>
                    setState(() => _query = value.toLowerCase()),
              ),
            ],
          ),
        ),
        if (groups.isEmpty)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 24),
            child: Text(
              'No topics match your search.',
              style: TextStyle(fontSize: 14, color: tokens.inkSoft),
            ),
          )
        else
          for (final group in groups) ...<Widget>[
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 20),
              child: AppSectionHeader(title: group.name),
            ),
            for (final sub in group.subcategories)
              _topicRow(tokens, group, sub),
          ],
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 8),
          child: Align(
            alignment: Alignment.centerLeft,
            child: AppTextLink(
              key: const ValueKey('onboarding-browse-categories'),
              label: 'Browse all categories',
              icon: Icons.explore_outlined,
              onPressed: widget.onBrowseCategories,
            ),
          ),
        ),
      ],
    );
  }

  /// Membentuk satu baris subkategori dengan indikator pilihan aktif.
  Widget _topicRow(
    AppThemeTokens tokens,
    CategoryCatalogGroup group,
    CategoryCatalogSubcategory sub,
  ) {
    final selected = widget.selectedKeys.contains(sub.key);
    return AppListRow(
      key: ValueKey('onboarding-topic-row-${sub.key}'),
      title: sub.name,
      subtitle: '${group.name} · ${sub.arxivCategory}',
      selected: selected,
      leading: Icon(
        selected ? Icons.check_circle : Icons.radio_button_unchecked,
        size: 22,
        color: selected ? tokens.copper : tokens.inkFaint,
      ),
      onTap: () => widget.onToggle(sub.key),
    );
  }
}

/// Menampilkan lima format bawaan sebagai pilihan default laporan.
class OnboardingFormatStep extends StatelessWidget {
  /// Membuat langkah format dengan pilihan tunggal dan aksi pilih.
  const OnboardingFormatStep({
    super.key,
    required this.options,
    required this.selectedVersion,
    required this.onSelect,
  });

  final List<OnboardingFormatOption> options;
  final String selectedVersion;
  final ValueChanged<String> onSelect;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 20),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              Text(
                'How should reports read?',
                style: TextStyle(
                  fontSize: 28,
                  height: 1.15,
                  fontWeight: FontWeight.w700,
                  color: tokens.ink,
                ),
              ),
              const SizedBox(height: 10),
              Text(
                'This is your default format. You can pick another one for each paper.',
                style: TextStyle(fontSize: 15, height: 1.5, color: tokens.ink2),
              ),
              const SizedBox(height: 12),
            ],
          ),
        ),
        for (final option in options)
          _formatRow(tokens, option, option.version == selectedVersion),
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 14, 20, 0),
          child: Text(
            'Want something different? Create your own formats later in Settings › My formats.',
            style: TextStyle(fontSize: 13, height: 1.5, color: tokens.inkSoft),
          ),
        ),
      ],
    );
  }

  /// Membentuk baris radio format dengan state terpilih dari token tema.
  Widget _formatRow(
    AppThemeTokens tokens,
    OnboardingFormatOption option,
    bool selected,
  ) {
    return Semantics(
      selected: selected,
      button: true,
      child: InkWell(
        key: ValueKey('onboarding-format-${option.version}'),
        onTap: () => onSelect(option.version),
        child: Container(
          constraints: const BoxConstraints(minHeight: 72),
          padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 10),
          decoration: BoxDecoration(
            color: selected
                ? tokens.copper.withValues(alpha: 0.07)
                : tokens.transparent,
            border: Border(top: BorderSide(color: tokens.borderSoft)),
          ),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Container(
                width: 24,
                height: 24,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  border: Border.all(
                    color: selected ? tokens.copper : tokens.inkFaint,
                    width: 2,
                  ),
                ),
                child: selected
                    ? Center(
                        child: Container(
                          width: 12,
                          height: 12,
                          decoration: BoxDecoration(
                            shape: BoxShape.circle,
                            color: tokens.copper,
                          ),
                        ),
                      )
                    : null,
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(
                      option.label,
                      style: TextStyle(
                        fontSize: 15,
                        fontWeight: selected
                            ? FontWeight.w700
                            : FontWeight.w600,
                        color: tokens.ink,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      option.description,
                      style: TextStyle(
                        fontSize: 12,
                        height: 1.4,
                        color: tokens.inkSoft,
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Menampilkan toggle notifikasi nonaktif dan waktu harian nyata.
class OnboardingNotifyStep extends StatelessWidget {
  /// Membuat langkah notify dengan snapshot port dan waktu tersimpan.
  const OnboardingNotifyStep({
    super.key,
    required this.snapshot,
    required this.dailyTime,
    required this.timezone,
    required this.onPickTime,
  });

  final NotificationPreferenceSnapshot? snapshot;
  final TimeOfDay? dailyTime;
  final String timezone;
  final VoidCallback onPickTime;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final preferences = snapshot?.preferences;
    final message = snapshot == null || snapshot!.message.isEmpty
        ? 'You can change these later in Settings.'
        : snapshot!.message;
    final time = dailyTime == null
        ? 'Not set'
        : formatOnboardingTime(dailyTime!);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 20),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              Text(
                'Stay in the loop',
                style: TextStyle(
                  fontSize: 28,
                  height: 1.15,
                  fontWeight: FontWeight.w700,
                  color: tokens.ink,
                ),
              ),
              const SizedBox(height: 10),
              Text(
                'We tell you when a list is ready or a report finishes. Nothing else.',
                style: TextStyle(fontSize: 15, height: 1.5, color: tokens.ink2),
              ),
              const SizedBox(height: 16),
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              for (final kind in NotificationKind.values)
                AppSwitchRow(
                  key: ValueKey(
                    'onboarding-notification-toggle-${kind.keyName}',
                  ),
                  title: kind.label,
                  value: preferences?.isEnabled(kind) ?? false,
                  onChanged: null,
                ),
              AppValueRow(
                key: const ValueKey('onboarding-daily-time'),
                label: 'Daily list time',
                value: '$time · $timezone',
                onTap: onPickTime,
              ),
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 12, 20, 0),
          child: AppStatusBanner(
            key: const ValueKey('onboarding-notification-notice'),
            message: message,
            tone: AppStatusTone.info,
          ),
        ),
      ],
    );
  }
}
