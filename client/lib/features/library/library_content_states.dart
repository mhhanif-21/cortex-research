// Bagian state konten pustaka: skeleton, kosong tanpa data, dan kosong karena filter.
part of 'library_screen.dart';

/// Menampilkan kerangka daftar selama halaman pertama sedang dimuat.
class _LibrarySkeleton extends StatelessWidget {
  const _LibrarySkeleton();

  @override
  Widget build(BuildContext context) {
    return const Padding(
      key: ValueKey('library-skeleton'),
      padding: EdgeInsets.only(top: 16),
      child: AppSkeletonList(rows: 4),
    );
  }
}

/// Menampilkan ajakan awal saat pengguna belum memiliki laporan tersimpan.
class _LibraryEmpty extends StatelessWidget {
  const _LibraryEmpty({this.onExploreRequested});

  final VoidCallback? onExploreRequested;

  @override
  Widget build(BuildContext context) {
    return KeyedSubtree(
      key: const ValueKey('library-empty'),
      child: AppEmptyState(
        icon: Icons.bookmarks_outlined,
        title: 'No reports yet',
        message:
            'Finished reports are saved here so you can read, rate and search them later.',
        actionLabel: onExploreRequested == null ? null : 'Go to Today',
        onAction: onExploreRequested,
      ),
    );
  }
}

/// Menampilkan pesan bahwa filter aktif tidak menemukan laporan apa pun.
class _LibraryNoResults extends StatelessWidget {
  const _LibraryNoResults({required this.onClearFilters});

  final VoidCallback onClearFilters;

  @override
  Widget build(BuildContext context) {
    return KeyedSubtree(
      key: const ValueKey('library-no-results'),
      child: AppEmptyState(
        icon: Icons.search_off_outlined,
        title: 'No reports match',
        message:
            'Nothing matches the current search or filters. Try fewer words or remove a filter.',
        actionLabel: 'Clear filters',
        onAction: onClearFilters,
      ),
    );
  }
}
