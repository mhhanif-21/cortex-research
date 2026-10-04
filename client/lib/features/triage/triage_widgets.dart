// Bagian dari triage_screen.dart: sub-widget bagian abstrak dan kontrol skor.

part of 'triage_screen.dart';

// ─── Abstract section ─────────────────────────────────────────────────────────

class _AbstractSection extends StatelessWidget {
  const _AbstractSection({
    required this.text,
    required this.expanded,
    required this.onToggle,
  });

  final String text;
  final bool expanded;
  final VoidCallback onToggle;

  static const int _previewChars = 240;

  @override
  Widget build(BuildContext context) {
    final isLong = text.length > _previewChars;
    final displayText =
        (!expanded && isLong) ? '${text.substring(0, _previewChars)}…' : text;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          'Abstract',
          style: GoogleFonts.ibmPlexSans(
            fontSize: 11.5,
            fontWeight: FontWeight.w600,
            color: AppColors.inkFaint,
            letterSpacing: 0.6,
          ),
        ),
        const SizedBox(height: 8),
        Text(
          displayText,
          style: GoogleFonts.ibmPlexSans(
            fontSize: 13.5,
            color: AppColors.ink,
            height: 1.6,
          ),
        ),
        if (isLong) ...[
          const SizedBox(height: 6),
          InkWell(
            onTap: onToggle,
            borderRadius: BorderRadius.circular(4),
            child: Padding(
              padding: const EdgeInsets.symmetric(vertical: 4, horizontal: 2),
              child: Text(
                expanded ? 'Show less' : 'Show more',
                style: GoogleFonts.ibmPlexSans(
                  fontSize: 12.5,
                  fontWeight: FontWeight.w600,
                  color: AppColors.copper,
                ),
              ),
            ),
          ),
        ],
      ],
    );
  }
}

// ─── Score controls section (chips + synchronized TextField) ──────────────────

class _ScoreControlsSection extends StatelessWidget {
  const _ScoreControlsSection({
    required this.scoreController,
    required this.selectedScore,
    required this.validationError,
    required this.onScoreSelected,
  });

  final TextEditingController scoreController;
  final int? selectedScore;
  final String? validationError;
  final ValueChanged<int> onScoreSelected;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          'Interest score (1–10)',
          style: GoogleFonts.ibmPlexSans(
            fontSize: 12,
            fontWeight: FontWeight.w600,
            color: AppColors.inkSoft,
            letterSpacing: 0.3,
          ),
        ),
        const SizedBox(height: 8),
        // Ergonomic 1-10 chips row (≥40dp touch target)
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: Row(
            children: List.generate(10, (index) {
              final val = index + 1;
              final isSelected = selectedScore == val;
              return Padding(
                padding: const EdgeInsets.only(right: 6),
                child: InkWell(
                  borderRadius: BorderRadius.circular(8),
                  onTap: () => onScoreSelected(val),
                  child: AnimatedContainer(
                    duration: const Duration(milliseconds: 140),
                    width: 38,
                    height: 38,
                    alignment: Alignment.center,
                    decoration: BoxDecoration(
                      color: isSelected ? AppColors.copper : AppColors.surface2,
                      borderRadius: BorderRadius.circular(8),
                      border: Border.all(
                        color: isSelected ? AppColors.copper : AppColors.border,
                        width: isSelected ? 1.6 : 1.0,
                      ),
                    ),
                    child: Text(
                      '$val',
                      style: GoogleFonts.ibmPlexMono(
                        fontSize: 13,
                        fontWeight: FontWeight.w600,
                        color: isSelected ? AppColors.surface : AppColors.ink,
                      ),
                    ),
                  ),
                ),
              );
            }),
          ),
        ),
        const SizedBox(height: 10),
        // Synchronized TextField for direct typing and test key requirement
        TextField(
          key: const ValueKey('triage-score-field'),
          controller: scoreController,
          keyboardType: TextInputType.number,
          style: GoogleFonts.ibmPlexSans(
            fontSize: 13,
            color: AppColors.ink,
          ),
          decoration: InputDecoration(
            labelText: 'Skor minat (1-10)',
            errorText: validationError,
            isDense: true,
            contentPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
            border: OutlineInputBorder(
              borderRadius: BorderRadius.circular(8),
              borderSide: const BorderSide(color: AppColors.border),
            ),
            enabledBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(8),
              borderSide: const BorderSide(color: AppColors.border),
            ),
            focusedBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(8),
              borderSide: const BorderSide(color: AppColors.copper, width: 1.4),
            ),
          ),
        ),
      ],
    );
  }
}
