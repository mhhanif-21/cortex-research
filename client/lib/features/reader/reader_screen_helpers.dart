// Purpose: helper format, pencarian figur, dan pratinjau gambar.
part of 'reader_screen.dart';

extension _ReaderScreenHelpers on _ReaderScreenState {
  // Delete Button (two-tap inline)

  Widget _deleteButton(ReaderViewState state, ReaderThemeTokens tokens) {
    return AnimatedSwitcher(
      duration: const Duration(milliseconds: 200),
      child: _deleteConfirmPending
          ? OutlinedButton(
              key: const ValueKey('reader-delete-confirm'),
              onPressed: () async {
                _applyStateMutation(() => _deleteConfirmPending = false);
                await viewModel.deleteReport();
              },
              style: OutlinedButton.styleFrom(
                foregroundColor: AppColors.terracotta,
                side: const BorderSide(color: AppColors.terracotta, width: 1.2),
                padding: const EdgeInsets.symmetric(
                  horizontal: 10,
                  vertical: 6,
                ),
                minimumSize: Size.zero,
              ),
              child: const Text('Confirm delete?'),
            )
          : IconButton(
              key: const ValueKey('reader-delete'),
              tooltip: 'Delete report',
              onPressed: () {
                _applyStateMutation(() => _deleteConfirmPending = true);
                Future.delayed(const Duration(seconds: 4), () {
                  if (mounted) {
                    _applyStateMutation(() => _deleteConfirmPending = false);
                  }
                });
              },
              icon: Icon(
                Icons.delete_outline,
                size: 20,
                color: tokens.textSoft,
              ),
            ),
    );
  }

  // Helpers

  ThemeData _themeData(ReaderTheme theme) {
    return ReaderThemeTokens.forTheme(theme).apply();
  }

  ReaderFigure? _findFigure(ReaderReport report, String id) {
    final cleanId = id.trim().toLowerCase();
    for (final figure in report.figures) {
      final figId = figure.id.trim().toLowerCase();
      if (figId == cleanId ||
          figId.endsWith(cleanId) ||
          cleanId.endsWith(figId)) {
        return figure;
      }
    }
    return null;
  }

  Uri? _assetUri(ReaderReport report, String? assetPath) {
    if (assetPath == null ||
        !RegExp(
          report.previewRoomId == null
              ? '^/v1/reports/${RegExp.escape(report.id)}/assets/$uuidPattern\$'
              : '^/v1/format-studio/rooms/${RegExp.escape(report.previewRoomId!)}/assets/$uuidPattern\$',
        ).hasMatch(assetPath) ||
        assetPath.contains('..') ||
        assetPath.contains('\\')) {
      return null;
    }
    final base = report.assetBaseUri;
    if (base == null || base.scheme.toLowerCase() != 'https') return null;
    return base.resolve(assetPath.substring(1));
  }

  void _showFullScreenImage(
    BuildContext context,
    Uri imageUri,
    ReaderAssetLoader? loader,
    String caption, {
    int index = 1,
    int total = 1,
    VoidCallback? openInPaper,
  }) {
    final transformController = TransformationController();
    double currentScale = 1.0;

    showDialog<void>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (dialogContext, setModalState) {
          void updateScale(double newScale) {
            final clamped = newScale.clamp(0.5, 4.0);
            setModalState(() {
              currentScale = clamped;
              transformController.value = Matrix4.identity()
                ..scaleByDouble(clamped, clamped, clamped, 1);
            });
          }

          return Dialog.fullscreen(
            child: Scaffold(
              backgroundColor: const Color(0xFF0D0F12),
              appBar: AppBar(
                backgroundColor: const Color(0xFF14171A),
                foregroundColor: AppColors.onOverlay,
                leading: IconButton(
                  icon: const Icon(Icons.close_rounded),
                  onPressed: () => Navigator.of(ctx).pop(),
                ),
                title: Text(
                  caption.isNotEmpty ? caption : 'Figure preview',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: GoogleFonts.ibmPlexSans(
                    fontSize: 14,
                    color: AppColors.onOverlay,
                  ),
                ),
                actions: <Widget>[
                  TextButton(
                    key: const ValueKey('reader-figure-viewer-open'),
                    onPressed: openInPaper,
                    child: Text(
                      'Open in paper',
                      style: GoogleFonts.ibmPlexSans(
                        fontSize: 12.5,
                        color: openInPaper == null
                            ? AppColors.onOverlay.withAlpha(120)
                            : AppColors.copper,
                      ),
                    ),
                  ),
                ],
              ),
              body: Stack(
                children: [
                  Center(
                    child: InteractiveViewer(
                      transformationController: transformController,
                      minScale: 0.5,
                      maxScale: 4.0,
                      onInteractionEnd: (_) {
                        final scale = transformController.value
                            .getMaxScaleOnAxis();
                        setModalState(() => currentScale = scale);
                      },
                      child: ReaderAssetImage(
                        uri: imageUri,
                        loader: loader,
                        errorBuilder: (context, error, stackTrace) => Text(
                          'Figure image is not reachable right now.',
                          key: const ValueKey('reader-figure-viewer-error'),
                          style: GoogleFonts.ibmPlexSans(
                            fontSize: 13,
                            color: AppColors.onOverlay,
                          ),
                        ),
                      ),
                    ),
                  ),
                  Positioned(
                    top: 12,
                    right: 16,
                    child: Text(
                      'Figure $index of $total',
                      key: const ValueKey('reader-figure-viewer-counter'),
                      style: GoogleFonts.ibmPlexMono(
                        fontSize: 11.5,
                        color: AppColors.onOverlay,
                      ),
                    ),
                  ),
                  // Bottom zoom controls bar (.fig-controls from prototype)
                  Positioned(
                    bottom: 24,
                    left: 0,
                    right: 0,
                    child: Center(
                      child: Container(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 14,
                          vertical: 6,
                        ),
                        decoration: BoxDecoration(
                          color: const Color(0xFF1B1E22).withAlpha(235),
                          borderRadius: BorderRadius.circular(999),
                          border: Border.all(color: AppColors.overlayBorder),
                          boxShadow: [
                            BoxShadow(
                              color: AppColors.overlay.withAlpha(100),
                              blurRadius: 16,
                              offset: const Offset(0, 4),
                            ),
                          ],
                        ),
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            IconButton(
                              icon: Icon(
                                Icons.remove_rounded,
                                color: AppColors.onOverlay.withAlpha(179),
                                size: 20,
                              ),
                              onPressed: () => updateScale(currentScale - 0.25),
                            ),
                            Padding(
                              padding: const EdgeInsets.symmetric(
                                horizontal: 10,
                              ),
                              child: Text(
                                '${(currentScale * 100).round()}%',
                                style: GoogleFonts.ibmPlexMono(
                                  color: AppColors.onOverlay,
                                  fontSize: 13,
                                  fontWeight: FontWeight.w600,
                                ),
                              ),
                            ),
                            IconButton(
                              icon: Icon(
                                Icons.add_rounded,
                                color: AppColors.onOverlay.withAlpha(179),
                                size: 20,
                              ),
                              onPressed: () => updateScale(currentScale + 0.25),
                            ),
                            Container(
                              width: 1,
                              height: 18,
                              color: AppColors.overlayBorderStrong,
                              margin: const EdgeInsets.symmetric(horizontal: 4),
                            ),
                            IconButton(
                              icon: Icon(
                                Icons.refresh_rounded,
                                color: AppColors.onOverlay.withAlpha(179),
                                size: 18,
                              ),
                              tooltip: 'Reset zoom',
                              onPressed: () => updateScale(1.0),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                ],
              ),
            ),
          );
        },
      ),
    );
  }
}

String _formatMathLatex(String formula) {
  var result = formula.trim();
  result = result.replaceAllMapped(
    RegExp(
      r'\\(?:text|mathrm|mathbf|mathit|operatorname|textbf|textit)\{([^}]*)\}',
    ),
    (m) => m.group(1) ?? '',
  );
  result = result
      .replaceAll(r'\mathbb{R}', 'ℝ')
      .replaceAll(r'\mathbb{N}', 'ℕ')
      .replaceAll(r'\mathbb{Z}', 'ℤ')
      .replaceAll(r'\mathbb{C}', 'ℂ')
      .replaceAll(r'\mathbb{Q}', 'ℚ')
      .replaceAll(r'\mathbb{E}', '𝔼')
      .replaceAll(r'\Delta', 'Δ')
      .replaceAll(r'\Gamma', 'Γ')
      .replaceAll(r'\Theta', 'Θ')
      .replaceAll(r'\Lambda', 'Λ')
      .replaceAll(r'\Xi', 'Ξ')
      .replaceAll(r'\Pi', 'Π')
      .replaceAll(r'\Sigma', 'Σ')
      .replaceAll(r'\Upsilon', 'Υ')
      .replaceAll(r'\Phi', 'Φ')
      .replaceAll(r'\Psi', 'Ψ')
      .replaceAll(r'\Omega', 'Ω')
      .replaceAll(r'\alpha', 'α')
      .replaceAll(r'\beta', 'β')
      .replaceAll(r'\gamma', 'γ')
      .replaceAll(r'\delta', 'δ')
      .replaceAll(r'\varepsilon', 'ε')
      .replaceAll(r'\epsilon', 'ε')
      .replaceAll(r'\zeta', 'ζ')
      .replaceAll(r'\eta', 'η')
      .replaceAll(r'\vartheta', 'θ')
      .replaceAll(r'\theta', 'θ')
      .replaceAll(r'\iota', 'ι')
      .replaceAll(r'\kappa', 'κ')
      .replaceAll(r'\lambda', 'λ')
      .replaceAll(r'\mu', 'μ')
      .replaceAll(r'\nu', 'ν')
      .replaceAll(r'\xi', 'ξ')
      .replaceAll(r'\pi', 'π')
      .replaceAll(r'\varrho', 'ρ')
      .replaceAll(r'\rho', 'ρ')
      .replaceAll(r'\sigma', 'σ')
      .replaceAll(r'\tau', 'τ')
      .replaceAll(r'\upsilon', 'υ')
      .replaceAll(r'\varphi', 'φ')
      .replaceAll(r'\phi', 'φ')
      .replaceAll(r'\chi', 'χ')
      .replaceAll(r'\psi', 'ψ')
      .replaceAll(r'\omega', 'ω')
      .replaceAll(r'\ell', 'ℓ');

  result = result.replaceAllMapped(
    RegExp(r'\\frac\{([^}]*)\}\{([^}]*)\}'),
    (m) => '(${m.group(1)} / ${m.group(2)})',
  );
  result = result.replaceAllMapped(
    RegExp(r'\\sqrt\{([^}]*)\}'),
    (m) => '√(${m.group(1)})',
  );

  result = result
      .replaceAll(r'\left(', '(')
      .replaceAll(r'\right)', ')')
      .replaceAll(r'\left[', '[')
      .replaceAll(r'\right]', ']')
      .replaceAll(r'\left\{', '{')
      .replaceAll(r'\right\}', '}')
      .replaceAll(r'\left|', '|')
      .replaceAll(r'\right|', '|')
      .replaceAll(r'\langle', '⟨')
      .replaceAll(r'\rangle', '⟩')
      .replaceAll(r'\sum', '∑')
      .replaceAll(r'\prod', '∏')
      .replaceAll(r'\int', '∫')
      .replaceAll(r'\partial', '∂')
      .replaceAll(r'\nabla', '∇')
      .replaceAll(r'\infty', '∞')
      .replaceAll(r'\approx', ' ≈ ')
      .replaceAll(r'\sim', ' ~ ')
      .replaceAll(r'\neq', ' ≠ ')
      .replaceAll(r'\leq', ' ≤ ')
      .replaceAll(r'\le', ' ≤ ')
      .replaceAll(r'\geq', ' ≥ ')
      .replaceAll(r'\ge', ' ≥ ')
      .replaceAll(r'\ll', ' ≪ ')
      .replaceAll(r'\gg', ' ≫ ')
      .replaceAll(r'\notin', ' ∉ ')
      .replaceAll(r'\in', ' ∈ ')
      .replaceAll(r'\times', ' × ')
      .replaceAll(r'\cdot', ' · ')
      .replaceAll(r'\pm', ' ± ')
      .replaceAll(r'\mp', ' ∓ ')
      .replaceAll(r'\div', ' ÷ ')
      .replaceAll(r'\to', ' → ')
      .replaceAll(r'\rightarrow', ' → ')
      .replaceAll(r'\leftarrow', ' ← ')
      .replaceAll(r'\Rightarrow', ' ⇒ ')
      .replaceAll(r'\forall', ' ∀ ')
      .replaceAll(r'\exists', ' ∃ ')
      .replaceAll(r'\%', '%')
      .replaceAll(RegExp(r'\\[,;!]|\\quad|\\qquad'), ' ');

  const superscripts = {
    '0': '⁰',
    '1': '¹',
    '2': '²',
    '3': '³',
    '4': '⁴',
    '5': '⁵',
    '6': '⁶',
    '7': '⁷',
    '8': '⁸',
    '9': '⁹',
    '+': '⁺',
    '-': '⁻',
    '=': '⁼',
    '(': '⁽',
    ')': '⁾',
    'a': 'ᵃ',
    'b': 'ᵇ',
    'c': 'ᶜ',
    'd': 'ᵈ',
    'e': 'ᵉ',
    'i': 'ⁱ',
    'j': 'ʲ',
    'k': 'ᵏ',
    'm': 'ᵐ',
    'n': 'ⁿ',
    'p': 'ᵖ',
    'r': 'ʳ',
    's': 'ˢ',
    't': 'ᵗ',
    'x': 'ˣ',
    'y': 'ʸ',
    'z': 'ᶻ',
    'T': 'ᵀ',
    'A': 'ᴬ',
    'B': 'ᴮ',
  };
  result = result.replaceAllMapped(RegExp(r'\^\{([^}]+)\}|\^([0-9a-zA-Z+-])'), (
    match,
  ) {
    final content = match.group(1) ?? match.group(2) ?? '';
    return content.split('').map((c) => superscripts[c] ?? c).join();
  });

  const subscripts = {
    '0': '₀',
    '1': '₁',
    '2': '₂',
    '3': '₃',
    '4': '₄',
    '5': '₅',
    '6': '₆',
    '7': '₇',
    '8': '₈',
    '9': '₉',
    '+': '₊',
    '-': '₋',
    '=': '₌',
    '(': '₍',
    ')': '₎',
    'a': 'ₐ',
    'e': 'ₑ',
    'h': 'ₕ',
    'i': 'ᵢ',
    'j': 'ⱼ',
    'k': 'ₖ',
    'l': 'ₗ',
    'm': 'ₘ',
    'n': 'ₙ',
    'o': 'ₒ',
    'p': 'ₚ',
    'r': 'ᵣ',
    's': 'ₛ',
    't': 'ₜ',
    'u': 'ᵤ',
    'v': 'ᵥ',
    'x': 'ₓ',
  };
  result = result.replaceAllMapped(RegExp(r'_\{([^}]+)\}|_([0-9a-zA-Z+-])'), (
    match,
  ) {
    final content = match.group(1) ?? match.group(2) ?? '';
    if (content.split('').any((c) => !subscripts.containsKey(c))) {
      return '_$content';
    }
    return content.split('').map((c) => subscripts[c] ?? c).join();
  });

  result = result.replaceAll(RegExp(r'[{}]'), '');
  return result.replaceAll(RegExp(r' +'), ' ').trim();
}
