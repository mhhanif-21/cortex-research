// Menyediakan konfirmasi keluar yang dipakai bersama oleh dua tingkat editor.
import 'package:flutter/material.dart';

/// Meminta keputusan eksplisit tanpa membuang draft ketika dialog ditutup.
Future<bool> confirmSelectionDiscard(BuildContext context) async =>
    await showDialog<bool>(
      context: context,
      barrierDismissible: false,
      builder: (context) => AlertDialog(
        title: const Text('Discard changes?'),
        content: const Text(
          'Your changes have not been saved. Leave without saving?',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(context).pop(false),
            child: const Text('Keep editing'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(context).pop(true),
            child: const Text('Discard changes'),
          ),
        ],
      ),
    ) ??
    false;
