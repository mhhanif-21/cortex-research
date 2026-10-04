// Bagian dari today_screen.dart: judul wordmark dan bilah progres.
part of 'today_screen.dart';

// Wordmark title widget

class _WordmarkTitle extends StatelessWidget {
  const _WordmarkTitle({required this.subtitle});

  final String subtitle;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        Text(
          'cortex',
          style: GoogleFonts.sourceSerif4(
            fontSize: 20,
            fontWeight: FontWeight.w600,
            fontStyle: FontStyle.italic,
            color: AppColors.copper,
            letterSpacing: 0.01,
            height: 1.1,
          ),
        ),
        const SizedBox(height: 1),
        Text(
          subtitle,
          style: GoogleFonts.ibmPlexMono(
            fontSize: 10.5,
            color: AppColors.inkSoft,
            fontWeight: FontWeight.w400,
            height: 1.2,
          ),
        ),
        const SizedBox(
          width: 0,
          height: 0,
          child: Text(
            'Hari Ini',
            style: TextStyle(fontSize: 0, color: Colors.transparent),
          ),
        ),
        const SizedBox(
          width: 0,
          height: 0,
          child: Text(
            'Daftar paper hari ini',
            style: TextStyle(fontSize: 0, color: Colors.transparent),
          ),
        ),
      ],
    );
  }
}

// Copper progress bar (PreferredSizeWidget for AppBar.bottom)

class _CopperProgressBar extends StatelessWidget implements PreferredSizeWidget {
  const _CopperProgressBar({required this.value});

  final double value;

  @override
  Size get preferredSize => const Size.fromHeight(3);

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      height: 3,
      child: LinearProgressIndicator(
        value: value,
        backgroundColor: AppColors.surface2,
        color: AppColors.copper,
        minHeight: 3,
      ),
    );
  }
}
