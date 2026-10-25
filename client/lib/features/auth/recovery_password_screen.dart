// Menyelesaikan reset sandi tanpa meminta sandi lama atau membuka shell akun.

import 'package:flutter/material.dart';

import '../../core/auth/password_recovery.dart';
import '../../core/auth/supabase_auth.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_fields.dart';
import '../../core/ui/app_state_views.dart';
import 'auth_validation.dart';

/// Menampilkan form recovery atau penolakan tautan secara eksplisit.
class RecoveryPasswordScreen extends StatefulWidget {
  /// Menerima hasil validasi callback dan aksi kembali masuk dari shell.
  const RecoveryPasswordScreen({
    super.key,
    required this.controller,
    required this.accepted,
    required this.onSignIn,
  });
  final PasswordRecoveryController controller;
  final bool accepted;
  final VoidCallback onSignIn;

  /// Membuat state form tanpa menyimpan kata sandi ke perangkat.
  @override
  State<RecoveryPasswordScreen> createState() => _RecoveryPasswordScreenState();
}

/// Mengelola field sandi hanya selama layar recovery terpasang.
class _RecoveryPasswordScreenState extends State<RecoveryPasswordScreen> {
  final _password = TextEditingController();
  final _confirmation = TextEditingController();
  bool _saving = false;
  bool _completed = false;
  String? _error;

  /// Menghapus field sensitif ketika layar ditutup.
  @override
  void dispose() {
    _password.dispose();
    _confirmation.dispose();
    super.dispose();
  }

  /// Memvalidasi sandi dan menjaga form tetap tersedia pada kegagalan jaringan.
  Future<void> _submit() async {
    if (_saving) return;
    final error =
        validateNewPassword(_password.text) ??
        (_password.text != _confirmation.text
            ? 'Passwords do not match.'
            : null);
    setState(() => _error = error);
    if (error != null) return;
    setState(() => _saving = true);
    final result = await widget.controller.complete(_password.text);
    if (!mounted) return;
    setState(() {
      _saving = false;
      _completed = result == AuthOperationStatus.success;
      _error = _completed
          ? null
          : result == AuthOperationStatus.noSession
          ? 'Recovery session expired. Request a new email.'
          : 'Password could not be updated. Try again.';
      if (_completed) {
        _password.clear();
        _confirmation.clear();
      }
    });
  }

  /// Menahan akses aplikasi sampai pengguna masuk dengan sandi yang baru.
  @override
  Widget build(BuildContext context) => PopScope(
    canPop: false,
    child: Scaffold(
      appBar: AppBar(
        title: const Text('Reset password'),
        automaticallyImplyLeading: false,
      ),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(24),
          children: [
            if (!widget.accepted || _completed) ...[
              AppStatusBanner(
                message: _completed
                    ? 'Password updated. Sign in to continue.'
                    : 'This recovery link is invalid, expired, or already used. Request a new email on this device.',
                tone: _completed ? AppStatusTone.success : AppStatusTone.error,
              ),
              const SizedBox(height: 20),
              AppPrimaryButton(label: 'Sign in', onPressed: widget.onSignIn),
            ] else ...[
              AppTextField(
                key: const ValueKey('recovery-password'),
                label: 'New password',
                controller: _password,
                obscureText: true,
              ),
              const SizedBox(height: 16),
              AppTextField(
                key: const ValueKey('recovery-confirmation'),
                label: 'Confirm password',
                controller: _confirmation,
                obscureText: true,
              ),
              const SizedBox(height: 20),
              if (_error != null)
                AppStatusBanner(message: _error!, tone: AppStatusTone.error),
              AppPrimaryButton(
                key: const ValueKey('recovery-submit'),
                label: 'Update password',
                loading: _saving,
                onPressed: _submit,
              ),
              TextButton(
                onPressed: widget.onSignIn,
                child: const Text('Cancel and sign in'),
              ),
            ],
          ],
        ),
      ),
    ),
  );
}
