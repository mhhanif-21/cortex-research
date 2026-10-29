// Memulihkan kegagalan pemeriksaan profil tanpa meminta pengguna memulai ulang aplikasi.
import 'package:flutter/material.dart';
import 'onboarding_controller.dart';

/// Menyediakan retry tunggal dengan status akses yang tetap dibatasi server.
class ProfileRecoveryScreen extends StatefulWidget {
  /// Mengikat pesan awal dan operasi pemeriksaan profil yang sesungguhnya.
  const ProfileRecoveryScreen({
    super.key,
    required this.message,
    required this.onRetry,
  });
  final String message;
  final Future<LoginResult> Function() onRetry;

  /// Membentuk state request agar ketukan berulang tidak membuat pemeriksaan ganda.
  @override
  State<ProfileRecoveryScreen> createState() => _ProfileRecoveryScreenState();
}

/// Membedakan gangguan sementara dari profil yang belum tersedia.
class _ProfileRecoveryScreenState extends State<ProfileRecoveryScreen> {
  bool _busy = false;
  LoginResult? _result;

  /// Menjalankan pemeriksaan ulang dan mempertahankan layar bila akses belum siap.
  Future<void> _retry() async {
    if (_busy) return;
    setState(() => _busy = true);
    LoginResult result;
    try {
      result = await widget.onRetry();
    } on Object {
      result = const LoginResult.unavailable();
    }
    if (mounted) {
      setState(() {
        _busy = false;
        _result = result;
      });
    }
  }

  /// Menampilkan status aman dan satu aksi pemulihan yang dapat dijalankan kembali.
  @override
  Widget build(BuildContext context) => Scaffold(
    body: Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(Icons.account_circle_outlined),
            const SizedBox(height: 12),
            Text(
              _result?.kind == LoginResultKind.profileNotProvisioned
                  ? 'Profile not available'
                  : 'Unable to open your workspace',
              style: Theme.of(context).textTheme.titleLarge,
            ),
            const SizedBox(height: 8),
            Text(
              _result?.safeMessage ?? widget.message,
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 16),
            if (_busy)
              const CircularProgressIndicator()
            else
              FilledButton(onPressed: _retry, child: const Text('Retry')),
          ],
        ),
      ),
    ),
  );
}
