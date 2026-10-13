// Utilitas kanonik tanggal dan waktu klien agar format tidak disalin per layar.

const List<String> _monthAbbreviations = <String>[
  'Jan',
  'Feb',
  'Mar',
  'Apr',
  'Mei',
  'Jun',
  'Jul',
  'Agu',
  'Sep',
  'Okt',
  'Nov',
  'Des',
];

/// Menambahkan offset zona waktu Asia/Jakarta (UTC+7) pada nilai UTC.
DateTime jakartaTime(DateTime value) =>
    value.toUtc().add(const Duration(hours: 7));

/// Menghasilkan tanggal lokal Jakarta berformat YYYY-MM-DD dari nilai UTC.
String jakartaDate(DateTime value) => formatDateYmd(jakartaTime(value));

/// Memformat komponen tanggal nilai apa adanya menjadi YYYY-MM-DD.
String formatDateYmd(DateTime value) {
  final month = value.month.toString().padLeft(2, '0');
  final day = value.day.toString().padLeft(2, '0');
  return '${value.year}-$month-$day';
}

/// Memformat jam dan menit nilai apa adanya menjadi HH:MM.
String formatTimeHm(DateTime value) {
  final hour = value.hour.toString().padLeft(2, '0');
  final minute = value.minute.toString().padLeft(2, '0');
  return '$hour:$minute';
}

/// Memformat jam, menit, dan detik nilai apa adanya menjadi HH:MM:SS.
String formatTimeHms(DateTime value) {
  final second = value.second.toString().padLeft(2, '0');
  return '${formatTimeHm(value)}:$second';
}

/// Memformat tanggal dan waktu lokal menjadi "d MMM yyyy, HH:MM".
String formatDayMonthYearTime(DateTime value) {
  final month = value.month >= 1 && value.month <= 12
      ? _monthAbbreviations[value.month - 1]
      : '${value.month}';
  return '${value.day} $month ${value.year}, ${formatTimeHm(value)}';
}

/// Memformat timestamp riwayat audit menjadi "d MMM yyyy, HH:MM WIB".
String formatAuditTimestamp(DateTime value) {
  const auditMonths = <String>[
    'Jan',
    'Feb',
    'Mar',
    'Apr',
    'Mei',
    'Jun',
    'Jul',
    'Agt',
    'Sep',
    'Okt',
    'Nov',
    'Des',
  ];
  final month = value.month >= 1 && value.month <= 12
      ? auditMonths[value.month - 1]
      : '${value.month}';
  return '${value.day} $month ${value.year}, ${formatTimeHm(value)} WIB';
}

/// Mengurai teks tanggal menjadi DateTime UTC tanpa komponen waktu; null bila gagal.
DateTime? parseDateUtc(String value) {
  final parsed = DateTime.tryParse(value.trim());
  if (parsed == null) return null;
  return DateTime.utc(parsed.year, parsed.month, parsed.day);
}
