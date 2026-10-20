// Menyediakan kolom input, pencarian, dan baris pilihan untuk layar UI v2.
// Seluruh warna memakai token tema agar tiga tema dan dua mode berlaku otomatis.

import 'package:flutter/material.dart';

import '../theme/app_theme_tokens.dart';

/// Kolom input dengan label di atas dan pesan error di bawah.
class AppTextField extends StatelessWidget {
  /// Membuat kolom input dengan konfigurasi keyboard dan error.
  const AppTextField({
    super.key,
    required this.label,
    required this.controller,
    this.hint,
    this.errorText,
    this.onChanged,
    this.keyboardType,
    this.obscureText = false,
    this.enabled = true,
    this.textInputAction,
    this.onSubmitted,
  });

  final String label;
  final TextEditingController controller;
  final String? hint;
  final String? errorText;
  final ValueChanged<String>? onChanged;
  final TextInputType? keyboardType;
  final bool obscureText;
  final bool enabled;
  final TextInputAction? textInputAction;
  final ValueChanged<String>? onSubmitted;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(
          label,
          style: TextStyle(
            fontSize: 13,
            fontWeight: FontWeight.w600,
            color: tokens.inkSoft,
          ),
        ),
        const SizedBox(height: 6),
        TextField(
          controller: controller,
          enabled: enabled,
          keyboardType: keyboardType,
          obscureText: obscureText,
          textInputAction: textInputAction,
          onChanged: onChanged,
          onSubmitted: onSubmitted,
          style: TextStyle(color: tokens.ink),
          decoration: InputDecoration(
            hintText: hint,
            hintStyle: TextStyle(color: tokens.inkFaint),
            filled: true,
            fillColor: tokens.surface,
            contentPadding: const EdgeInsets.symmetric(
              horizontal: 14,
              vertical: 14,
            ),
            enabledBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(14),
              borderSide: BorderSide(color: tokens.border),
            ),
            focusedBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(14),
              borderSide: BorderSide(color: tokens.copper),
            ),
            disabledBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(14),
              borderSide: BorderSide(color: tokens.borderSoft),
            ),
            errorBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(14),
              borderSide: BorderSide(color: tokens.terracotta),
            ),
            focusedErrorBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(14),
              borderSide: BorderSide(color: tokens.terracotta),
            ),
            errorText: errorText,
            errorStyle: TextStyle(color: tokens.terracottaText),
          ),
        ),
      ],
    );
  }
}

/// Kolom pencarian dengan ikon dan tombol hapus saat berisi teks.
class AppSearchField extends StatefulWidget {
  /// Membuat kolom pencarian dengan nilai awal opsional.
  const AppSearchField({
    super.key,
    required this.controller,
    required this.hint,
    this.onChanged,
  });

  final TextEditingController controller;
  final String hint;
  final ValueChanged<String>? onChanged;

  @override
  State<AppSearchField> createState() => _AppSearchFieldState();
}

class _AppSearchFieldState extends State<AppSearchField> {
  @override
  void initState() {
    super.initState();
    widget.controller.addListener(_onTextChanged);
  }

  @override
  void dispose() {
    widget.controller.removeListener(_onTextChanged);
    super.dispose();
  }

  void _onTextChanged() {
    if (mounted) setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final hasText = widget.controller.text.isNotEmpty;
    return TextField(
      controller: widget.controller,
      onChanged: widget.onChanged,
      style: TextStyle(color: tokens.ink),
      decoration: InputDecoration(
        hintText: widget.hint,
        hintStyle: TextStyle(color: tokens.inkFaint),
        prefixIcon: Icon(Icons.search, size: 20, color: tokens.inkSoft),
        suffixIcon: hasText
            ? IconButton(
                tooltip: 'Clear search',
                onPressed: () {
                  widget.controller.clear();
                  widget.onChanged?.call('');
                },
                icon: Icon(Icons.close, size: 20, color: tokens.inkSoft),
              )
            : null,
        filled: true,
        fillColor: tokens.surface,
        contentPadding: const EdgeInsets.symmetric(
          horizontal: 14,
          vertical: 14,
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: BorderSide(color: tokens.border),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: BorderSide(color: tokens.copper),
        ),
      ),
    );
  }
}

/// Baris switch dengan judul, deskripsi, dan state aktif.
class AppSwitchRow extends StatelessWidget {
  /// Membuat baris switch dengan aksi perubahan.
  const AppSwitchRow({
    super.key,
    required this.title,
    required this.value,
    this.subtitle,
    this.onChanged,
  });

  final String title;
  final String? subtitle;
  final bool value;
  final ValueChanged<bool>? onChanged;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return SwitchListTile(
      value: value,
      onChanged: onChanged,
      contentPadding: const EdgeInsets.symmetric(horizontal: 4),
      title: Text(title, style: TextStyle(color: tokens.ink)),
      subtitle: subtitle == null
          ? null
          : Text(subtitle!, style: TextStyle(color: tokens.inkSoft)),
      activeThumbColor: tokens.onCopper,
      activeTrackColor: tokens.copper,
    );
  }
}

/// Baris checkbox dengan judul dan deskripsi opsional.
class AppCheckboxRow extends StatelessWidget {
  /// Membuat baris checkbox dengan aksi perubahan.
  const AppCheckboxRow({
    super.key,
    required this.title,
    required this.value,
    this.subtitle,
    this.onChanged,
  });

  final String title;
  final String? subtitle;
  final bool value;
  final ValueChanged<bool?>? onChanged;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return CheckboxListTile(
      value: value,
      onChanged: onChanged,
      contentPadding: const EdgeInsets.symmetric(horizontal: 4),
      title: Text(title, style: TextStyle(color: tokens.ink)),
      subtitle: subtitle == null
          ? null
          : Text(subtitle!, style: TextStyle(color: tokens.inkSoft)),
      activeColor: tokens.copper,
      checkColor: tokens.onCopper,
      side: BorderSide(color: tokens.borderStrong),
    );
  }
}
