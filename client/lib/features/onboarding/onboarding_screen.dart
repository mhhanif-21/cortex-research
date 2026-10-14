// Purpose: merender layar entri email/kata sandi Supabase khusus pemilik.
// Pembuatan profil, kategori, dan topik sengaja tidak ada karena penyediaan profil pemilik dilakukan sebelum pemilik membuka klien ini.

import 'package:flutter/material.dart';

import 'onboarding_controller.dart';

class OnboardingScreen extends StatefulWidget {
  const OnboardingScreen({
    super.key,
    required this.controller,
    required this.onAuthenticated,
  });

  final OnboardingController controller;
  final VoidCallback onAuthenticated;

  @override
  State<OnboardingScreen> createState() => _OnboardingScreenState();
}

class _OnboardingScreenState extends State<OnboardingScreen> {
  late final TextEditingController _email;
  late final TextEditingController _password;

  OnboardingController get controller => widget.controller;

  @override
  void initState() {
    super.initState();
    _email = TextEditingController();
    _password = TextEditingController();
    controller.addListener(_onStateChanged);
  }

  @override
  void dispose() {
    controller.removeListener(_onStateChanged);
    _email.dispose();
    _password.dispose();
    super.dispose();
  }

  void _onStateChanged() {
    if (mounted) setState(() {});
  }

  Future<void> _signIn() async {
    final authenticated = await controller.signIn(
      email: _email.text,
      password: _password.text,
    );
    if (authenticated && mounted) widget.onAuthenticated();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        automaticallyImplyLeading: false,
        title: const Text('Sign in'),
      ),
      body: ListView(
        padding: const EdgeInsets.all(20),
        children: <Widget>[
          const Text(
            'Cortex Research',
            style: TextStyle(fontSize: 24, fontWeight: FontWeight.bold),
          ),
          const SizedBox(height: 8),
          const Text('Sign in with your Supabase account.'),
          const SizedBox(height: 24),
          TextField(
            key: const ValueKey('email-field'),
            controller: _email,
            keyboardType: TextInputType.emailAddress,
            autocorrect: false,
            enableSuggestions: false,
            decoration: const InputDecoration(labelText: 'Email'),
          ),
          const SizedBox(height: 12),
          TextField(
            key: const ValueKey('password-field'),
            controller: _password,
            obscureText: true,
            autocorrect: false,
            enableSuggestions: false,
            decoration: const InputDecoration(labelText: 'Password'),
          ),
          const SizedBox(height: 16),
          FilledButton(
            key: const ValueKey('sign-in'),
            onPressed: controller.authStatus == AuthStatus.loading
                ? null
                : _signIn,
            child: controller.authStatus == AuthStatus.loading
                ? const SizedBox(
                    height: 20,
                    width: 20,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : const Text('Sign in'),
          ),
          if (controller.authError != null) _errorText(controller.authError!),
        ],
      ),
    );
  }

  Widget _errorText(String message) => Padding(
    padding: const EdgeInsets.only(top: 12),
    child: Semantics(
      key: const ValueKey('login-error'),
      liveRegion: true,
      label: message,
      child: Text(
        message,
        style: TextStyle(color: Theme.of(context).colorScheme.error),
      ),
    ),
  );
}
