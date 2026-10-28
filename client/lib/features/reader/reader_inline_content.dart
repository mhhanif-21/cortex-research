// Merender subset inline bersama tanpa menjalankan HTML atau memuat aset eksternal.
import 'package:flutter/material.dart';
import 'safe_markdown.dart';

/// Mengubah markup inline menjadi span dengan code dan rumus yang terlindungi.
class ReaderInlineContent {
  /// Membatasi kedalaman markup bersarang agar input tetap terukur.
  static List<InlineSpan> spans(
    String text,
    TextStyle style, {
    required Widget Function(String formula, bool display) math,
    required void Function(String uri) openLink,
    int depth = 0,
  }) {
    if (depth > 12) return [TextSpan(text: text, style: style)];
    final result = <InlineSpan>[];
    var index = 0;
    final plain = StringBuffer();
    void flush() {
      if (plain.isEmpty) return;
      result.add(TextSpan(text: plain.toString(), style: style));
      plain.clear();
    }

    while (index < text.length) {
      final rest = text.substring(index);
      final mathStart = rest.startsWith(r'\(') || rest.startsWith(r'\[');
      if (mathStart) {
        final display = rest.startsWith(r'\[');
        final end = text.indexOf(display ? r'\]' : r'\)', index + 2);
        if (end >= 0) {
          flush();
          result.add(
            WidgetSpan(
              alignment: PlaceholderAlignment.middle,
              child: math(text.substring(index + 2, end), display),
            ),
          );
          index = end + 2;
          continue;
        }
      }
      if (rest.startsWith('\\') &&
          rest.length > 1 &&
          r'\`*_[]()'.contains(rest[1])) {
        plain.write(rest[1]);
        index += 2;
        continue;
      }
      if (rest.startsWith('`')) {
        final end = text.indexOf('`', index + 1);
        if (end > index + 1) {
          flush();
          result.add(
            TextSpan(
              text: text.substring(index + 1, end),
              style: style.copyWith(fontFamily: 'monospace'),
            ),
          );
          index = end + 1;
          continue;
        }
      }
      final link = RegExp(r'^\[([^\]]+)\]\(([^\s)]+)\)').firstMatch(rest);
      if (link != null) {
        flush();
        final label = link.group(1)!;
        final uri = link.group(2)!;
        if (SafeUriPolicy.isAllowed(uri)) {
          result.add(
            WidgetSpan(
              alignment: PlaceholderAlignment.middle,
              child: InkWell(
                onTap: () => openLink(uri),
                child: Text(
                  label,
                  style: style.copyWith(decoration: TextDecoration.underline),
                ),
              ),
            ),
          );
        } else {
          result.add(TextSpan(text: label, style: style));
        }
        index += link.end;
        continue;
      }
      String? marker;
      if (rest.startsWith('**')) marker = '**';
      if (rest.startsWith('__')) marker = '__';
      if (marker == null && (rest.startsWith('*') || rest.startsWith('_'))) {
        marker = rest[0];
      }
      // Underscore dalam identifier dan pemisah perkalian tetap literal.
      final wordBefore = index > 0 && RegExp(r'[\w]').hasMatch(text[index - 1]);
      if (marker != null && !(marker.contains('_') && wordBefore)) {
        final end = text.indexOf(marker, index + marker.length);
        final start = index + marker.length;
        if (end > start &&
            text[start].trim().isNotEmpty &&
            text[end - 1].trim().isNotEmpty) {
          flush();
          result.addAll(
            spans(
              text.substring(start, end),
              marker.length == 2
                  ? style.copyWith(fontWeight: FontWeight.bold)
                  : style.copyWith(fontStyle: FontStyle.italic),
              math: math,
              openLink: openLink,
              depth: depth + 1,
            ),
          );
          index = end + marker.length;
          continue;
        }
      }
      plain.write(text[index++]);
    }
    flush();
    return result;
  }
}
