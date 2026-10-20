// Menampilkan layar ubah kata sandi sesuai board ChangePassword.
// Validasi dilakukan lokal dan kegagalan endpoint tidak mengakhiri sesi aktif.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_fields.dart';
import '../../core/ui/app_state_views.dart';
import 'auth_repository.dart';
import 'auth_validation.dart';
import 'auth_widgets.dart';

/// Layar ubah kata sandi untuk sesi aktif.
class ChangePasswordScreen extends StatefulWidget {
  /// Membuat layar dengan repository dan aksi navigasi.
  const ChangePasswordScreen({
    super.key,
    required this.repository,
    this.onBack,
    this.onForgotCurrentPassword,
  });

  final AuthRepository repository;
  final VoidCallback? onBack;
  final VoidCallback? onForgotCurrentPassword;

  @override
  State<ChangePasswordScreen> createState() => _ChangePasswordScreenState();
}

class _ChangePasswordScreenState extends State<ChangePasswordScreen> {
  late final TextEditingController _current;
  late final TextEditingController _newPassword;
  late final TextEditingController _confirm;
  bool _submitting = false;
  String? _notice;
  String? _error;
  String? _currentError;
  String? _newError;
  String? _confirmError;

  @override
  void initState() {
    super.initState();
    _current = TextEditingController();
    _newPassword = TextEditingController();
    _confirm = TextEditingController();
    _newPassword.addListener(_onChanged);
    _confirm.addListener(_onChanged);
  }

  @override
  void dispose() {
    _newPassword.removeListener(_onChanged);
    _confirm.removeListener(_onChanged);
    _current.dispose();
    _newPassword.dispose();
    _confirm.dispose();
    super.dispose();
  }

  void _onChanged() {
    if (mounted) setState(() {});
  }

  Future<void> _submit() async {
    final currentError = _current.text.isEmpty
        ? 'Kata sandi saat ini wajib diisi.'
        : null;
    final newError = validateNewPassword(_newPassword.text);
    final confirmError = _confirm.text == _newPassword.text
        ? null
        : 'Konfirmasi kata sandi belum sama.';
    final sameAsCurrent = _newPassword.text == _current.text
        ? 'Kata sandi baru harus berbeda dari kata sandi saat ini.'
        : null;
    setState(() {
      _currentError = currentError;
      _newError = newError ?? sameAsCurrent;
      _confirmError = confirmError;
      _notice = null;
      _error = null;
    });
    if (currentError != null ||
        newError != null ||
        confirmError != null ||
        sameAsCurrent != null) {
      return;
    }
    setState(() => _submitting = true);
    final result = await widget.repository.changePassword(
      currentPassword: _current.text,
      newPassword: _newPassword.text,
    );
    if (!mounted) return;
    setState(() {
      _submitting = false;
      if (result.isSuccess) {
        _notice = 'Kata sandi diperbarui.';
        _current.clear();
        _newPassword.clear();
        _confirm.clear();
      } else {
        _error = result.safeMessage;
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final password = _newPassword.text;
    return Scaffold(
      backgroundColor: tokens.background,
      body: SafeArea(
        child: Column(
          children: <Widget>[
            AuthBackHeader(title: 'Change password', onBack: widget.onBack),
            Expanded(
              child: SingleChildScrollView(
                padding: const EdgeInsets.fromLTRB(24, 6, 24, 24),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: <Widget>[
                    const SizedBox(height: 20),
                    AppTextField(
                      key: const ValueKey('change-current-field'),
                      label: 'Current password',
                      controller: _current,
                      obscureText: true,
                      textInputAction: TextInputAction.next,
                      errorText: _currentError,
                    ),
                    const SizedBox(height: 6),
                    Align(
                      alignment: Alignment.centerRight,
                      child: AppTextLink(
                        label: 'Forgot your current password?',
                        onPressed: widget.onForgotCurrentPassword,
                      ),
                    ),
                    const SizedBox(height: 10),
                    AppTextField(
                      key: const ValueKey('change-new-field'),
                      label: 'New password',
                      controller: _newPassword,
                      obscureText: true,
                      textInputAction: TextInputAction.next,
                      errorText: _newError,
                    ),
                    const SizedBox(height: 18),
                    AppTextField(
                      key: const ValueKey('change-confirm-field'),
                      label: 'Confirm new password',
                      controller: _confirm,
                      obscureText: true,
                      textInputAction: TextInputAction.done,
                      errorText: _confirmError,
                      onSubmitted: (_) => _submit(),
                    ),
                    const SizedBox(height: 18),
                    AuthRequirement(
                      label: 'At least 8 characters',
                      met: password.length >= 8,
                    ),
                    const SizedBox(height: 8),
                    AuthRequirement(
                      label: 'Both passwords match',
                      met:
                          _confirm.text.isNotEmpty && _confirm.text == password,
                    ),
                    const SizedBox(height: 8),
                    AuthRequirement(
                      label: 'Different from your current password',
                      met: password.isNotEmpty && password != _current.text,
                    ),
                    if (_notice != null) ...<Widget>[
                      const SizedBox(height: 16),
                      AppStatusBanner(
                        message: _notice!,
                        tone: AppStatusTone.success,
                      ),
                    ],
                    if (_error != null) ...<Widget>[
                      const SizedBox(height: 16),
                      KeyedSubtree(
                        key: const ValueKey('change-error'),
                        child: AppStatusBanner(
                          message: _error!,
                          tone: AppStatusTone.error,
                        ),
                      ),
                    ],
                  ],
                ),
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 24),
              child: Column(
                children: <Widget>[
                  AppPrimaryButton(
                    key: const ValueKey('change-submit'),
                    label: 'Update password',
                    expand: true,
                    loading: _submitting,
                    onPressed: _submit,
                  ),
                  const SizedBox(height: 10),
                  Text(
                    'You will stay signed in on this device.',
                    textAlign: TextAlign.center,
                    style: TextStyle(fontSize: 12, color: tokens.inkSoft),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
