// Purpose: aksi inti layar pembaca berupa toast dan navigasi gulir judul.
part of 'reader_screen.dart';

extension _ReaderScreenCoreActions on _ReaderScreenState {
  void _showToast(String msg, {IconData icon = Icons.check_rounded}) {
    _toastTimer?.cancel();
    _applyStateMutation(() {
      _toastMessage = msg;
      _toastIcon = icon;
    });
    _toastTimer = Timer(const Duration(milliseconds: 2200), () {
      if (mounted) _applyStateMutation(() => _toastMessage = null);
    });
  }

  List<SafeMarkdownNode> _getNodes(String markdown) {
    if (_lastParsedMarkdown != markdown) {
      _lastParsedMarkdown = markdown;
      _cachedNodes = SafeMarkdownParser.parse(markdown);
    }
    return _cachedNodes;
  }

  /// Menggulir ke heading memakai offset hasil pengukuran, lalu jatuh ke rasio.
  void _scrollToHeading(int headingIndex, int totalNodes) {
    if (!_scrollController.hasClients) return;
    final measured = _headingOffsets[headingIndex];
    final max = _scrollController.position.maxScrollExtent;
    final targetOffset =
        measured ?? (headingIndex / (totalNodes == 0 ? 1 : totalNodes)) * max;
    _scrollController.animateTo(
      targetOffset.clamp(0.0, max),
      duration: const Duration(milliseconds: 500),
      curve: Curves.easeOutCubic,
    );
  }
}
