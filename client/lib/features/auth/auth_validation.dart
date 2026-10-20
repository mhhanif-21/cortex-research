// Menyediakan validasi lokal ringan untuk layar autentikasi.
// Validasi hanya menyaring input yang jelas salah sebelum memanggil penyedia.

final RegExp _emailPattern = RegExp(r'^[^@\s]+@[^@\s]+\.[^@\s]+$');
final RegExp _letterPattern = RegExp(r'[A-Za-z]');
final RegExp _digitPattern = RegExp(r'[0-9]');

/// Mengembalikan pesan kesalahan email atau null bila bentuknya wajar.
String? validateAuthEmail(String value) {
  final trimmed = value.trim();
  if (trimmed.isEmpty) return 'Email wajib diisi.';
  if (!_emailPattern.hasMatch(trimmed)) return 'Format email belum benar.';
  return null;
}

/// Mengembalikan pesan kesalahan kata sandi baru atau null bila memenuhi syarat.
String? validateNewPassword(String value) {
  if (value.length < 8) return 'Kata sandi minimal 8 karakter.';
  if (!_letterPattern.hasMatch(value) || !_digitPattern.hasMatch(value)) {
    return 'Kata sandi harus memuat huruf dan angka.';
  }
  return null;
}
