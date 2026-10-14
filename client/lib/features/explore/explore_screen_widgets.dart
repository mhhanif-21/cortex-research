// Bagian komponen tampilan privat layar explore: kartu aksi, chip, label, dan tile kandidat.
part of 'explore_screen.dart';

// Action card

class _ActionCard extends StatefulWidget {
  const _ActionCard({
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.onTap,
  });

  final IconData icon;
  final String title;
  final String subtitle;
  final VoidCallback onTap;

  @override
  State<_ActionCard> createState() => _ActionCardState();
}

class _ActionCardState extends State<_ActionCard>
    with SingleTickerProviderStateMixin {
  bool _pressed = false;

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      onTapDown: (_) => setState(() => _pressed = true),
      onTapUp: (_) {
        setState(() => _pressed = false);
        widget.onTap();
      },
      onTapCancel: () => setState(() => _pressed = false),
      child: AnimatedScale(
        scale: _pressed ? 0.98 : 1.0,
        duration: const Duration(milliseconds: 100),
        curve: Curves.easeOut,
        child: Container(
          padding: const EdgeInsets.all(18),
          decoration: BoxDecoration(
            color: context._surface,
            borderRadius: BorderRadius.circular(16),
            border: Border.all(color: context._outline, width: 1),
          ),
          child: Row(
            children: [
              // Icon container
              Container(
                width: 46,
                height: 46,
                decoration: BoxDecoration(
                  color: context._surfaceContainer,
                  borderRadius: BorderRadius.circular(13),
                ),
                child: Icon(widget.icon, color: context._primary, size: 22),
              ),
              const SizedBox(width: 16),
              // Text
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      widget.title,
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    const SizedBox(height: 3),
                    Text(
                      widget.subtitle,
                      style: Theme.of(context).textTheme.bodySmall,
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 10),
              Icon(
                Icons.chevron_right_rounded,
                color: context._onSurfaceFaint,
                size: 20,
              ),
            ],
          ),
        ),
      ),
    );
  }
}

// Info chip (skipped / no-html)

class _InfoChip extends StatelessWidget {
  const _InfoChip(this.label);
  final String label;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: context._surfaceContainer,
        borderRadius: BorderRadius.circular(20),
        border: Border.all(color: context._outline, width: 1),
      ),
      child: Text(label, style: Theme.of(context).textTheme.labelMedium),
    );
  }
}

// Section label

class _SectionLabel extends StatelessWidget {
  const _SectionLabel(this.text);
  final String text;

  @override
  Widget build(BuildContext context) {
    return Text(
      text,
      style: Theme.of(context).textTheme.labelLarge?.copyWith(
        letterSpacing: 0.4,
        color: context._onSurfaceVariant,
      ),
    );
  }
}

// Candidate tile

class _CandidateTile extends StatelessWidget {
  const _CandidateTile({
    required this.candidate,
    required this.isSelected,
    required this.onToggle,
  });

  final ExploreCandidate candidate;
  final bool isSelected;
  final VoidCallback onToggle;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      selected: isSelected,
      child: InkWell(
        onTap: onToggle,
        splashColor: context._primary.withAlpha(20),
        highlightColor: context._primary.withAlpha(10),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 14),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              // Checkbox
              Padding(
                padding: const EdgeInsets.only(top: 1),
                child: Checkbox(
                  value: isSelected,
                  activeColor: context._primary,
                  checkColor: context._onPrimary,
                  side: BorderSide(color: context._outline, width: 1.5),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(5),
                  ),
                  onChanged: (val) {
                    if (val != null) onToggle();
                  },
                ),
              ),
              const SizedBox(width: 10),

              // Paper details
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      candidate.title,
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    const SizedBox(height: 5),
                    Text(
                      _formatAuthors(candidate),
                      style: Theme.of(context).textTheme.bodySmall,
                    ),
                    const SizedBox(height: 8),
                    _ExpandableAbstract(
                      text: candidate.abstractId ?? candidate.abstractEn,
                    ),
                    const SizedBox(height: 8),
                    // arXiv ID pill
                    Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 8,
                        vertical: 3,
                      ),
                      decoration: BoxDecoration(
                        color: context._primaryContainer,
                        borderRadius: BorderRadius.circular(6),
                        border: Border.all(
                          color: context._primary.withAlpha(60),
                        ),
                      ),
                      child: Text(
                        'arXiv:${candidate.arxivId}',
                        style: Theme.of(context).textTheme.labelSmall?.copyWith(
                          fontWeight: FontWeight.w600,
                          color: context._primary,
                        ),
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

  String _formatAuthors(ExploreCandidate c) {
    final names = c.authors.take(3).join(', ');
    final suffix = c.authors.length > 3 ? ' et al.' : '';
    final date = formatDateYmd(c.publishedAt);
    return '$names$suffix · $date';
  }
}

// Expandable abstract

class _ExpandableAbstract extends StatefulWidget {
  const _ExpandableAbstract({required this.text});
  final String text;

  @override
  State<_ExpandableAbstract> createState() => _ExpandableAbstractState();
}

class _ExpandableAbstractState extends State<_ExpandableAbstract> {
  bool _expanded = false;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          widget.text,
          maxLines: _expanded ? null : 3,
          overflow: _expanded ? null : TextOverflow.ellipsis,
          style: Theme.of(context).textTheme.bodyMedium,
        ),
        GestureDetector(
          onTap: () => setState(() => _expanded = !_expanded),
          child: Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text(
              _expanded ? 'Show less' : 'Show more',
              style: Theme.of(context).textTheme.labelMedium?.copyWith(
                fontWeight: FontWeight.w600,
                color: context._primary,
              ),
            ),
          ),
        ),
      ],
    );
  }
}
