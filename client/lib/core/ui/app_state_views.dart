// Menyediakan state view bersama: kosong, error, skeleton, banner, dan langkah progres.
// Seluruh tampilan memakai token tema dan tidak menampilkan kode error mentah.

import 'package:flutter/material.dart';

import '../theme/app_theme_tokens.dart';
import 'app_controls.dart';

/// State kosong dengan ikon, penjelasan, dan satu aksi utama.
class AppEmptyState extends StatelessWidget {
  /// Membuat state kosong yang menyarankan langkah berikutnya.
  const AppEmptyState({
    super.key,
    required this.icon,
    required this.title,
    required this.message,
    this.actionLabel,
    this.onAction,
  });

  final IconData icon;
  final String title;
  final String message;
  final String? actionLabel;
  final VoidCallback? onAction;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 32),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          Container(
            width: 56,
            height: 56,
            decoration: BoxDecoration(
              color: tokens.surface2,
              shape: BoxShape.circle,
            ),
            child: Icon(icon, size: 26, color: tokens.inkSoft),
          ),
          const SizedBox(height: 16),
          Text(
            title,
            textAlign: TextAlign.center,
            style: TextStyle(
              fontSize: 22,
              fontWeight: FontWeight.w700,
              color: tokens.ink,
            ),
          ),
          const SizedBox(height: 8),
          Text(
            message,
            textAlign: TextAlign.center,
            style: TextStyle(fontSize: 14, height: 1.55, color: tokens.ink2),
          ),
          if (actionLabel != null) ...<Widget>[
            const SizedBox(height: 20),
            AppPrimaryButton(
              label: actionLabel!,
              onPressed: onAction,
              expand: true,
            ),
          ],
        ],
      ),
    );
  }
}

/// State error dengan aksi coba lagi dan pesan yang aman.
class AppErrorState extends StatelessWidget {
  /// Membuat state error tanpa membocorkan detail internal.
  const AppErrorState({
    super.key,
    this.title = 'Something went wrong',
    required this.message,
    this.onRetry,
    this.retryLabel = 'Try again',
  });

  final String title;
  final String message;
  final VoidCallback? onRetry;
  final String retryLabel;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 32),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          Container(
            width: 56,
            height: 56,
            decoration: BoxDecoration(
              color: tokens.terracottaTint,
              shape: BoxShape.circle,
            ),
            child: Icon(
              Icons.error_outline,
              size: 26,
              color: tokens.terracottaText,
            ),
          ),
          const SizedBox(height: 16),
          Text(
            title,
            textAlign: TextAlign.center,
            style: TextStyle(
              fontSize: 20,
              fontWeight: FontWeight.w700,
              color: tokens.ink,
            ),
          ),
          const SizedBox(height: 8),
          Text(
            message,
            textAlign: TextAlign.center,
            style: TextStyle(fontSize: 14, height: 1.55, color: tokens.ink2),
          ),
          if (onRetry != null) ...<Widget>[
            const SizedBox(height: 20),
            AppPrimaryButton(
              label: retryLabel,
              onPressed: onRetry,
              tone: AppButtonTone.secondary,
              expand: true,
            ),
          ],
        ],
      ),
    );
  }
}

/// State offline dengan pesan data tersimpan.
class AppOfflineBanner extends StatelessWidget {
  /// Membuat banner offline dengan pesan yang dapat disesuaikan.
  const AppOfflineBanner({
    super.key,
    this.message = 'You are offline. Showing what is saved on this phone.',
  });

  final String message;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Container(
      key: const ValueKey('app-offline-banner'),
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
      decoration: BoxDecoration(
        color: tokens.surface2,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: tokens.border),
      ),
      child: Row(
        children: <Widget>[
          Icon(Icons.cloud_off_outlined, size: 18, color: tokens.inkSoft),
          const SizedBox(width: 10),
          Expanded(
            child: Text(
              message,
              style: TextStyle(fontSize: 12.5, color: tokens.ink2),
            ),
          ),
        ],
      ),
    );
  }
}

/// Menetapkan nada visual banner status.
enum AppStatusTone { info, success, error }

/// Banner status untuk notice, keberhasilan, atau kegagalan.
class AppStatusBanner extends StatelessWidget {
  /// Membuat banner dengan nada dan aksi opsional.
  const AppStatusBanner({
    super.key,
    required this.message,
    this.tone = AppStatusTone.info,
    this.onAction,
    this.actionLabel,
  });

  final String message;
  final AppStatusTone tone;
  final VoidCallback? onAction;
  final String? actionLabel;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final (background, foreground, icon) = switch (tone) {
      AppStatusTone.info => (tokens.surface2, tokens.ink2, Icons.info_outline),
      AppStatusTone.success => (
        tokens.sageTint,
        tokens.sageText,
        Icons.check_circle_outline,
      ),
      AppStatusTone.error => (
        tokens.terracottaTint,
        tokens.terracottaText,
        Icons.error_outline,
      ),
    };
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
      decoration: BoxDecoration(
        color: background,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        children: <Widget>[
          Icon(icon, size: 18, color: foreground),
          const SizedBox(width: 10),
          Expanded(
            child: Text(
              message,
              style: TextStyle(fontSize: 13, color: foreground),
            ),
          ),
          if (actionLabel != null)
            TextButton(
              onPressed: onAction,
              style: TextButton.styleFrom(foregroundColor: foreground),
              child: Text(actionLabel!),
            ),
        ],
      ),
    );
  }
}

/// Blok skeleton dengan animasi halus yang menghormati pengaturan animasi.
class AppSkeleton extends StatefulWidget {
  /// Membuat skeleton dengan tinggi dan radius tertentu.
  const AppSkeleton({
    super.key,
    this.height = 72,
    this.width = double.infinity,
    this.radius = 12,
  });

  final double height;
  final double width;
  final double radius;

  @override
  State<AppSkeleton> createState() => _AppSkeletonState();
}

class _AppSkeletonState extends State<AppSkeleton>
    with SingleTickerProviderStateMixin {
  late final AnimationController _controller;

  @override
  void initState() {
    super.initState();
    _controller = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 1200),
    );
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (MediaQuery.disableAnimationsOf(context)) {
      _controller.stop();
      _controller.value = 0.5;
    } else if (!_controller.isAnimating) {
      _controller.repeat(reverse: true);
    }
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return AnimatedBuilder(
      animation: _controller,
      builder: (context, _) {
        final color = Color.lerp(
          tokens.surface,
          tokens.surface2,
          _controller.value,
        )!;
        return Container(
          width: widget.width,
          height: widget.height,
          decoration: BoxDecoration(
            color: color,
            borderRadius: BorderRadius.circular(widget.radius),
          ),
        );
      },
    );
  }
}

/// Daftar skeleton berbentuk row untuk daftar yang sedang dimuat.
class AppSkeletonList extends StatelessWidget {
  /// Membuat sejumlah row skeleton dengan jarak konsisten.
  const AppSkeletonList({super.key, this.rows = 4});

  final int rows;

  @override
  Widget build(BuildContext context) {
    return Column(
      key: const ValueKey('app-skeleton-list'),
      children: <Widget>[
        for (var index = 0; index < rows; index++) ...<Widget>[
          const AppSkeleton(height: 64),
          if (index != rows - 1) const SizedBox(height: 10),
        ],
      ],
    );
  }
}

/// Menampilkan langkah progres dengan label dan nilai kemajuan.
class AppProgressSteps extends StatelessWidget {
  /// Membuat progres dengan daftar langkah dan indeks aktif.
  const AppProgressSteps({
    super.key,
    required this.steps,
    required this.currentIndex,
    this.message,
  });

  final List<String> steps;
  final int currentIndex;
  final String? message;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final total = steps.isEmpty ? 1 : steps.length;
    final progress = ((currentIndex + 1) / total).clamp(0.0, 1.0);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Text(
          '${(currentIndex + 1).clamp(1, total)} of $total · ${steps.isEmpty ? '' : steps[currentIndex.clamp(0, total - 1)]}',
          style: TextStyle(
            fontSize: 13,
            fontWeight: FontWeight.w600,
            color: tokens.ink2,
          ),
        ),
        const SizedBox(height: 8),
        ClipRRect(
          borderRadius: BorderRadius.circular(4),
          child: LinearProgressIndicator(
            value: progress,
            minHeight: 6,
            backgroundColor: tokens.surface2,
            valueColor: AlwaysStoppedAnimation<Color>(tokens.copper),
          ),
        ),
        if (message != null) ...<Widget>[
          const SizedBox(height: 8),
          Text(
            message!,
            style: TextStyle(fontSize: 12.5, color: tokens.inkSoft),
          ),
        ],
      ],
    );
  }
}
