// Purpose: render the Indonesian onboarding flow required by S6-T02.
// Scope: deterministic local/API-backed MVP; native auth and permission
// adapters are intentionally injected later.

import 'package:flutter/material.dart';

import 'onboarding_controller.dart';

class OnboardingScreen extends StatefulWidget {
  const OnboardingScreen({super.key, required this.controller, required this.onSetupCompleted});

  final OnboardingController controller;
  final VoidCallback onSetupCompleted;

  @override
  State<OnboardingScreen> createState() => _OnboardingScreenState();
}

class _OnboardingScreenState extends State<OnboardingScreen> {
  late final TextEditingController _email;
  late final TextEditingController _password;
  late final TextEditingController _fetchTime;
  late final TextEditingController _notificationTime;
  late final TextEditingController _goal;
  late final TextEditingController _topic;

  OnboardingController get controller => widget.controller;

  @override
  void initState() {
    super.initState();
    _email = TextEditingController();
    _password = TextEditingController();
    _fetchTime = TextEditingController(text: controller.fetchTime);
    _notificationTime = TextEditingController(text: controller.notificationTime);
    _goal = TextEditingController(text: controller.goal);
    _topic = TextEditingController(text: controller.topic);
    controller.addListener(_onStateChanged);
  }

  @override
  void dispose() {
    controller.removeListener(_onStateChanged);
    _email.dispose();
    _password.dispose();
    _fetchTime.dispose();
    _notificationTime.dispose();
    _goal.dispose();
    _topic.dispose();
    super.dispose();
  }

  void _onStateChanged() => setState(() {});

  Future<void> _signIn() async {
    await controller.signIn(email: _email.text, password: _password.text);
  }

  Future<void> _saveSetup() async {
    final saved = await controller.saveSetup();
    if (saved && mounted) {
      // The app shell owns named-route navigation so RouteGuard/session checks
      // cannot be bypassed by a feature screen.
      widget.onSetupCompleted();
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Penyiapan awal')),
      body: ListView(
        padding: const EdgeInsets.all(20),
        children: <Widget>[
          const Text('Selamat datang', style: TextStyle(fontSize: 24, fontWeight: FontWeight.bold)),
          const SizedBox(height: 8),
          const Text('Masuk dan siapkan preferensi riset Anda dalam beberapa langkah.'),
          const SizedBox(height: 24),
          _sectionTitle('Masuk'),
          TextField(
            key: const ValueKey('email-field'),
            controller: _email,
            keyboardType: TextInputType.emailAddress,
            decoration: const InputDecoration(labelText: 'Email'),
          ),
          const SizedBox(height: 12),
          TextField(
            key: const ValueKey('password-field'),
            controller: _password,
            obscureText: true,
            decoration: const InputDecoration(labelText: 'Kata sandi'),
          ),
          const SizedBox(height: 8),
          const Text('Demo lokal: owner@example.com / password123'),
          const SizedBox(height: 12),
          FilledButton(
            key: const ValueKey('sign-in'),
            onPressed: controller.authStatus == AuthStatus.loading ? null : _signIn,
            child: const Text('Masuk'),
          ),
          if (controller.authError != null) _errorText(controller.authError!),
          if (controller.canConfigure) ...[
            const SizedBox(height: 24),
            _buildPermissionSection(),
            const SizedBox(height: 24),
            _buildSetupSection(),
          ],
        ],
      ),
    );
  }

  Widget _buildPermissionSection() {
    final status = switch (controller.permissionState) {
      NotificationPermissionState.granted => 'Izin notifikasi aktif.',
      NotificationPermissionState.denied => 'Izin ditolak. Anda tetap dapat masuk melalui inbox.',
      NotificationPermissionState.unknown => 'Izin notifikasi dapat dilewati dan diatur nanti.',
    };
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        _sectionTitle('Izin notifikasi'),
        Text(status),
        const SizedBox(height: 8),
        Wrap(
          spacing: 8,
          children: <Widget>[
            OutlinedButton(
              key: const ValueKey('allow-notifications'),
              onPressed: () => controller.requestNotificationPermission(allow: true),
              child: const Text('Izinkan notifikasi'),
            ),
            TextButton(
              key: const ValueKey('deny-notifications'),
              onPressed: () => controller.requestNotificationPermission(allow: false),
              child: const Text('Lewati untuk sekarang'),
            ),
          ],
        ),
      ],
    );
  }

  Widget _buildSetupSection() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        _sectionTitle('Preferensi awal'),
        const Text('Zona waktu: Asia/Jakarta'),
        const SizedBox(height: 12),
        _timeField(
          key: const ValueKey('fetch-time-field'),
          controller: _fetchTime,
          label: 'Waktu ambil paper',
          onChanged: (value) => controller.updateSchedule(fetch: value),
          error: controller.fieldErrors['fetchTime'],
        ),
        const SizedBox(height: 12),
        _timeField(
          key: const ValueKey('notification-time-field'),
          controller: _notificationTime,
          label: 'Waktu notifikasi',
          onChanged: (value) => controller.updateSchedule(notification: value),
          error: controller.fieldErrors['notificationTime'],
        ),
        const SizedBox(height: 12),
        _textField(
          key: const ValueKey('goal-field'),
          controller: _goal,
          label: 'Goal riset',
          onChanged: (value) => controller.updateContext(newGoal: value),
          error: controller.fieldErrors['goal'],
        ),
        const SizedBox(height: 12),
        _textField(
          key: const ValueKey('topic-field'),
          controller: _topic,
          label: 'Topik utama',
          onChanged: (value) => controller.updateContext(newTopic: value),
          error: controller.fieldErrors['topic'],
        ),
        const SizedBox(height: 12),
        DropdownButtonFormField<String>(
          key: const ValueKey('category-field'),
          value: controller.category,
          decoration: InputDecoration(labelText: 'Kategori', errorText: controller.fieldErrors['category']),
          items: const <DropdownMenuItem<String>>[
            DropdownMenuItem(value: 'machine-learning', child: Text('Machine learning')),
            DropdownMenuItem(value: 'nlp', child: Text('NLP')),
            DropdownMenuItem(value: 'computer-vision', child: Text('Computer vision')),
          ],
          onChanged: (value) => controller.updateContext(newCategory: value),
        ),
        SwitchListTile(
          key: const ValueKey('training-help-toggle'),
          contentPadding: EdgeInsets.zero,
          title: const Text('Bantuan pelatihan'),
          subtitle: Text(controller.trainingHelp ? 'Label bantuan aktif' : 'Label bantuan nonaktif'),
          value: controller.trainingHelp,
          onChanged: controller.setTrainingHelp,
        ),
        if (controller.saveError != null) _errorText(controller.saveError!),
        const SizedBox(height: 8),
        FilledButton(
          key: const ValueKey('save-setup'),
          onPressed: controller.isSaving ? null : _saveSetup,
          child: const Text('Simpan dan buka Today'),
        ),
      ],
    );
  }

  Widget _timeField({required Key key, required TextEditingController controller, required String label, required ValueChanged<String> onChanged, String? error}) {
    return TextField(
      key: key,
      controller: controller,
      onChanged: onChanged,
      decoration: InputDecoration(labelText: label, helperText: 'Format HH:MM · Asia/Jakarta', errorText: error),
    );
  }

  Widget _textField({required Key key, required TextEditingController controller, required String label, required ValueChanged<String> onChanged, String? error}) {
    return TextField(key: key, controller: controller, onChanged: onChanged, decoration: InputDecoration(labelText: label, errorText: error));
  }

  Widget _sectionTitle(String title) => Padding(
        padding: const EdgeInsets.only(bottom: 8),
        child: Text(title, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
      );

  Widget _errorText(String message) => Padding(
        padding: const EdgeInsets.only(top: 8),
        child: Semantics(liveRegion: true, label: message, child: Text(message, style: const TextStyle(color: Colors.red))),
      );
}
