// Purpose: hold deterministic onboarding/auth state for the local mobile MVP.
// Boundary: this controller is API-backed by an injectable fake repository;
// Supabase Auth and native permission adapters remain later integration work.

import 'package:flutter/foundation.dart';

import '../settings/settings_models.dart';

enum AuthStatus { signedOut, loading, signedIn, error }

enum NotificationPermissionState { unknown, granted, denied }

abstract interface class OnboardingRepository {
  Future<bool> signIn({required String email, required String password});

  Future<SettingsSnapshot> saveSettings(SettingsSnapshot settings);

  Future<NotificationPermissionState> requestNotificationPermission({required bool allow});
}

class FakeOnboardingRepository implements OnboardingRepository {
  FakeOnboardingRepository({this.initialSettings});

  final SettingsSnapshot? initialSettings;
  SettingsSnapshot? savedSettings;
  NotificationPermissionState permissionState = NotificationPermissionState.unknown;

  @override
  Future<bool> signIn({required String email, required String password}) async {
    return email.trim() == 'owner@example.com' && password == 'password123';
  }

  @override
  Future<SettingsSnapshot> saveSettings(SettingsSnapshot settings) async {
    savedSettings = settings.copyWith(version: (savedSettings?.version ?? 0) + 1);
    return savedSettings!;
  }

  @override
  Future<NotificationPermissionState> requestNotificationPermission({required bool allow}) async {
    permissionState = allow ? NotificationPermissionState.granted : NotificationPermissionState.denied;
    return permissionState;
  }
}

class OnboardingController extends ChangeNotifier {
  OnboardingController({required this.repository, SettingsSnapshot? initialSettings})
      : fetchTime = initialSettings?.fetchTime ?? '08:00',
        notificationTime = initialSettings?.notificationTime ?? '09:00',
        goal = initialSettings?.goal ?? '',
        topic = initialSettings?.topic ?? '',
        category = initialSettings?.category ?? 'machine-learning',
        trainingHelp = initialSettings?.trainingHelp ?? true;

  final OnboardingRepository repository;

  AuthStatus authStatus = AuthStatus.signedOut;
  NotificationPermissionState permissionState = NotificationPermissionState.unknown;
  String fetchTime;
  String notificationTime;
  String goal;
  String topic;
  String category;
  bool trainingHelp;
  String? authError;
  String? saveError;
  Map<String, String> fieldErrors = <String, String>{};
  bool isSaving = false;

  bool get canConfigure => authStatus == AuthStatus.signedIn;

  void updateSchedule({String? fetch, String? notification}) {
    if (fetch != null) fetchTime = fetch;
    if (notification != null) notificationTime = notification;
    notifyListeners();
  }

  void updateContext({String? newGoal, String? newTopic, String? newCategory}) {
    if (newGoal != null) goal = newGoal;
    if (newTopic != null) topic = newTopic;
    if (newCategory != null) category = newCategory;
    notifyListeners();
  }

  void setTrainingHelp(bool value) {
    trainingHelp = value;
    notifyListeners();
  }

  Future<bool> signIn({required String email, required String password}) async {
    authStatus = AuthStatus.loading;
    authError = null;
    notifyListeners();
    final valid = await repository.signIn(email: email, password: password);
    authStatus = valid ? AuthStatus.signedIn : AuthStatus.error;
    if (!valid) authError = 'Email atau kata sandi tidak valid.';
    notifyListeners();
    return valid;
  }

  Future<void> requestNotificationPermission({required bool allow}) async {
    permissionState = await repository.requestNotificationPermission(allow: allow);
    notifyListeners();
  }

  Future<bool> saveSetup() async {
    fieldErrors = SettingsValidation.validate(
      fetchTime: fetchTime,
      notificationTime: notificationTime,
      goal: goal,
      topic: topic,
      category: category,
    );
    saveError = null;
    if (fieldErrors.isNotEmpty) {
      notifyListeners();
      return false;
    }
    isSaving = true;
    notifyListeners();
    try {
      await repository.saveSettings(
        SettingsSnapshot(
          timezone: 'Asia/Jakarta',
          fetchTime: fetchTime,
          notificationTime: notificationTime,
          goal: goal.trim(),
          topic: topic.trim(),
          category: category,
          trainingHelp: trainingHelp,
        ),
      );
      return true;
    } catch (_) {
      saveError = 'Pengaturan belum tersimpan. Coba lagi.';
      return false;
    } finally {
      isSaving = false;
      notifyListeners();
    }
  }
}
