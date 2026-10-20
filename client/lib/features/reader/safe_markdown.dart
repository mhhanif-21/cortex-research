// Purpose: mengurai hanya subset Markdown yang diizinkan UI-READER-001.
// HTML mentah, skrip, jalur lokal, dan skema URI tidak aman tidak pernah menjadi widget.

enum SafeMarkdownNodeType {
  heading,
  paragraph,
  bullet,
  numbered,
  code,
  table,
  link,
  notice,
  visual,
  definition,
  callout,
  equation,
}

class SafeMarkdownNode {
  const SafeMarkdownNode({
    required this.type,
    this.text = '',
    this.level = 0,
    this.rows = const <List<String>>[],
    this.uri,
    this.safe = true,
  });

  final SafeMarkdownNodeType type;
  final String text;
  final int level;
  final List<List<String>> rows;
  final String? uri;
  final bool safe;
}

class SafeUriPolicy {
  const SafeUriPolicy._();

  static const allowedHosts = <String>{'arxiv.org', 'github.com', 'doi.org'};

  static bool isAllowed(String value) {
    final uri = Uri.tryParse(value.trim());
    if (uri == null || uri.scheme.toLowerCase() != 'https') return false;
    return allowedHosts.contains(uri.host.toLowerCase());
  }
}

class SafeMarkdownParser {
  const SafeMarkdownParser._();

  static final RegExp _heading = RegExp(r'^(#{1,6})\s+(.+)$');
  static final RegExp _bullet = RegExp(r'^(\s*)[-*+\u2212]\s+(.+)$');
  static final RegExp _numbered = RegExp(r'^(\s*)\d+[.)]\s+(.+)$');
  static final RegExp _definition = RegExp(
    r'^\*\*(.+?)\*\*\s*[:\u2014-]\s*(.+)$',
  );
  static final RegExp _calloutMarker = RegExp(r'^\[!(\w+)\]\s*(.*)$');
  static final RegExp _equationTag = RegExp(r'\\tag\{(\d+)\}');
  static final RegExp _link = RegExp(r'^\[([^\]]+)\]\(([^)]+)\)$');
  static final RegExp _unsafeTag = RegExp(
    r'<\s*(script|style|iframe|object|embed|form|input|button)\b',
    caseSensitive: false,
  );
  static final RegExp _htmlTag = RegExp(r'<[^>]*>');
  static final RegExp _visualMarker = RegExp(
    r'^<!--\s*cortex-visual:([A-Za-z0-9._:-]+)\s*-->$',
  );

  static List<SafeMarkdownNode> parse(String markdown) {
    final lines = markdown.replaceAll('\r\n', '\n').split('\n');
    final nodes = <SafeMarkdownNode>[];
    var inCode = false;
    final codeLines = <String>[];
    var index = 0;

    while (index < lines.length) {
      final rawLine = lines[index];
      final line = rawLine.trimRight();
      if (line.trim().startsWith('```')) {
        if (inCode) {
          nodes.add(
            SafeMarkdownNode(
              type: SafeMarkdownNodeType.code,
              text: codeLines.join('\n'),
            ),
          );
          codeLines.clear();
          inCode = false;
        } else {
          inCode = true;
        }
        index++;
        continue;
      }
      if (inCode) {
        codeLines.add(rawLine);
        index++;
        continue;
      }

      final visualMatch = _visualMarker.firstMatch(line.trim());
      if (visualMatch != null) {
        nodes.add(
          SafeMarkdownNode(
            type: SafeMarkdownNodeType.visual,
            text: visualMatch.group(1)!,
          ),
        );
        index++;
        continue;
      }

      if (_unsafeTag.hasMatch(line)) {
        nodes.add(
          const SafeMarkdownNode(
            type: SafeMarkdownNodeType.notice,
            text: 'Konten HTML atau script diblokir demi keamanan.',
          ),
        );
        index++;
        continue;
      }
      if (line.trim().isEmpty) {
        index++;
        continue;
      }

      final trimmed = line.trim();
      if (trimmed.startsWith(r'$$')) {
        final closed = trimmed.endsWith(r'$$') && trimmed.length > 4;
        final body = closed
            ? trimmed.substring(2, trimmed.length - 2)
            : trimmed.substring(2);
        final formulaLines = <String>[body];
        if (!closed) {
          while (index + 1 < lines.length &&
              !lines[index + 1].trim().endsWith(r'$$')) {
            index++;
            formulaLines.add(lines[index]);
          }
          if (index + 1 < lines.length) {
            index++;
            formulaLines.add(lines[index].trim().replaceAll(r'$$', ''));
          }
        }
        final formula = formulaLines.join(' ').trim();
        final tag = _equationTag.firstMatch(formula);
        nodes.add(
          SafeMarkdownNode(
            type: SafeMarkdownNodeType.equation,
            text: tag == null ? formula : formula.replaceAll(tag.group(0)!, ''),
            level: tag == null ? 0 : int.parse(tag.group(1)!),
          ),
        );
        index++;
        continue;
      }
      if (trimmed.startsWith('>')) {
        final quoteLines = <String>[];
        while (index < lines.length && lines[index].trim().startsWith('>')) {
          quoteLines.add(
            lines[index].trim().replaceFirst(RegExp(r'^>\s?'), ''),
          );
          index++;
        }
        final marker = _calloutMarker.firstMatch(quoteLines.first.trim());
        if (marker != null) {
          nodes.add(
            SafeMarkdownNode(
              type: SafeMarkdownNodeType.callout,
              text: _stripHtml(marker.group(2)!.trim()),
              rows: <List<String>>[
                <String>[_stripHtml(quoteLines.skip(1).join(' ').trim())],
              ],
            ),
          );
        } else {
          nodes.add(
            SafeMarkdownNode(
              type: SafeMarkdownNodeType.callout,
              text: '',
              rows: <List<String>>[
                <String>[_stripHtml(quoteLines.join(' ').trim())],
              ],
            ),
          );
        }
        continue;
      }
      final definition = _definition.firstMatch(trimmed);
      if (definition != null) {
        nodes.add(
          SafeMarkdownNode(
            type: SafeMarkdownNodeType.definition,
            text: _stripHtml(definition.group(1)!),
            rows: <List<String>>[
              <String>[_stripHtml(definition.group(2)!)],
            ],
          ),
        );
        index++;
        continue;
      }
      final heading = _heading.firstMatch(line.trim());
      if (heading != null) {
        nodes.add(
          SafeMarkdownNode(
            type: SafeMarkdownNodeType.heading,
            level: heading.group(1)!.length,
            text: _stripHtml(heading.group(2)!),
          ),
        );
        index++;
        continue;
      }
      if (_isTableStart(lines, index)) {
        final tableLines = <String>[];
        while (index < lines.length && lines[index].contains('|')) {
          tableLines.add(lines[index]);
          index++;
        }
        nodes.add(
          SafeMarkdownNode(
            type: SafeMarkdownNodeType.table,
            rows: _parseTable(tableLines),
          ),
        );
        continue;
      }
      final bullet = _bullet.firstMatch(line);
      if (bullet != null) {
        nodes.add(
          SafeMarkdownNode(
            type: SafeMarkdownNodeType.bullet,
            text: _stripHtml(bullet.group(2)!),
            level: _markerLevel(line, bullet.group(1)!.length),
          ),
        );
        index++;
        continue;
      }
      final numbered = _numbered.firstMatch(line);
      if (numbered != null) {
        nodes.add(
          SafeMarkdownNode(
            type: SafeMarkdownNodeType.numbered,
            text: _stripHtml(numbered.group(2)!),
            level: (numbered.group(1)!.length / 2).floor(),
          ),
        );
        index++;
        continue;
      }
      final link = _link.firstMatch(line.trim());
      if (link != null) {
        final uri = link.group(2)!.trim();
        nodes.add(
          SafeMarkdownNode(
            type: SafeMarkdownNodeType.link,
            text: _stripHtml(link.group(1)!),
            uri: uri,
            safe: SafeUriPolicy.isAllowed(uri),
          ),
        );
        index++;
        continue;
      }

      nodes.add(
        SafeMarkdownNode(
          type: SafeMarkdownNodeType.paragraph,
          text: _stripHtml(line.trim()),
        ),
      );
      index++;
    }
    if (inCode && codeLines.isNotEmpty) {
      nodes.add(
        SafeMarkdownNode(
          type: SafeMarkdownNodeType.code,
          text: codeLines.join('\n'),
        ),
      );
    }
    return List<SafeMarkdownNode>.unmodifiable(nodes);
  }

  /// Menghitung tingkat sarang list dari indentasi dan menandai pro dan kontra.
  static int _markerLevel(String line, int indent) {
    final marker = line.trimLeft().substring(0, 1);
    final depth = indent ~/ 2;
    if (marker == '+') return -1;
    if (marker == '\u2212') return -2;
    return depth;
  }

  static bool _isTableStart(List<String> lines, int index) {
    if (index + 1 >= lines.length || !lines[index].contains('|')) return false;
    final separator = lines[index + 1];
    return separator.contains('|') && RegExp(r'-{3,}').hasMatch(separator);
  }

  static List<List<String>> _parseTable(List<String> lines) {
    return lines
        .where((line) => !RegExp(r'^\s*\|?\s*:?-{3,}').hasMatch(line))
        .map(
          (line) => line
              .split('|')
              .map((cell) => _stripHtml(cell.trim()))
              .where((cell) => cell.isNotEmpty)
              .toList(growable: false),
        )
        .where((row) => row.isNotEmpty)
        .toList(growable: false);
  }

  static String _stripHtml(String value) => value.replaceAll(_htmlTag, '');
}
