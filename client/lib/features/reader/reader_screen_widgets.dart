// Purpose: widget privat tombol pil dan swatch tema.
part of 'reader_screen.dart';

// ─── Custom Floating Pill Button ─────────────────────────────────────────────

class _PillAction extends StatelessWidget {
  const _PillAction({
    this.icon,
    this.customIcon,
    required this.label,
    required this.color,
    required this.onTap,
  });

  final IconData? icon;
  final Widget? customIcon;
  final String label;
  final Color color;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return InkWell(
      borderRadius: BorderRadius.circular(20),
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 4),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            if (customIcon != null)
              customIcon!
            else if (icon != null)
              Icon(icon, size: 19, color: color),
            const SizedBox(height: 3),
            Text(
              label,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: GoogleFonts.ibmPlexSans(
                fontSize: 10,
                fontWeight: FontWeight.w500,
                color: color,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

// ─── Theme Swatch Circle ──────────────────────────────────────────────────────

class _ThemeSwatch extends StatelessWidget {
  const _ThemeSwatch({
    required this.label,
    required this.circleColor,
    required this.isActive,
    required this.onTap,
    this.border,
  });

  final String label;
  final Color circleColor;
  final bool isActive;
  final VoidCallback onTap;
  final BoxBorder? border;

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      onTap: onTap,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            width: 42,
            height: 42,
            decoration: BoxDecoration(
              color: circleColor,
              shape: BoxShape.circle,
              border: isActive
                  ? Border.all(color: AppColors.copper, width: 2.5)
                  : (border ?? Border.all(color: Colors.black12, width: 1)),
              boxShadow: [
                if (isActive)
                  BoxShadow(
                    color: AppColors.copper.withAlpha(80),
                    blurRadius: 8,
                  ),
              ],
            ),
          ),
          const SizedBox(height: 6),
          Text(
            label,
            style: GoogleFonts.ibmPlexSans(
              fontSize: 11.5,
              fontWeight: isActive ? FontWeight.w600 : FontWeight.normal,
              color: isActive ? AppColors.copper : AppColors.inkSoft,
            ),
          ),
        ],
      ),
    );
  }
}
