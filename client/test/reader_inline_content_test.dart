// Memverifikasi parser inline bersama dan perlindungan isi literal.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/features/reader/reader_inline_content.dart';

/// Memastikan markup prosa menjadi gaya tanpa merusak code, rumus dan identifier.
void main() {
  test('canonical prose labels become bold spans', () {
    final spans = ReaderInlineContent.spans(
      '**Masalah.** Isi paragraf.',
      const TextStyle(),
      math: (_, _) => const SizedBox(),
      openLink: (_) {},
    );
    expect((spans.first as TextSpan).text, 'Masalah.');
    expect((spans.first as TextSpan).style!.fontWeight, FontWeight.bold);
    expect((spans.last as TextSpan).text, ' Isi paragraf.');
  });
  for (final text in ['model_name', '2 * 3', '**unclosed', r'\*literal\*']) {
    test('literal content survives: $text', () {
      final spans = ReaderInlineContent.spans(
        text,
        const TextStyle(),
        math: (_, _) => const SizedBox(),
        openLink: (_) {},
      );
      expect(
        spans.whereType<TextSpan>().map((span) => span.text).join(),
        text == r'\*literal\*' ? '*literal*' : text,
      );
    });
  }
  test('code protects markdown and formula delimiters', () {
    var mathCalls = 0;
    final spans = ReaderInlineContent.spans(
      r'`**x** \(y\)`',
      const TextStyle(),
      math: (_, _) {
        mathCalls++;
        return const SizedBox();
      },
      openLink: (_) {},
    );
    expect((spans.single as TextSpan).text, r'**x** \(y\)');
    expect(mathCalls, 0);
  });
}
