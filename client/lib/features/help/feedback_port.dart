// Menyediakan port pengiriman feedback dan report problem aplikasi.
// Adapter bawaan menyatakan state belum tersedia tanpa klaim terkirim.

/// Menetapkan jenis kiriman umpan balik pengguna.
enum FeedbackKind { feedback, reportProblem }

/// Menyimpan isi kiriman umpan balik yang dikirim pengguna.
class FeedbackSubmission {
  /// Membuat kiriman dengan jenis, pesan, dan konteks opsional yang nyata.
  const FeedbackSubmission({
    required this.kind,
    required this.message,
    this.contactEmail,
    this.contextLabel,
  });

  final FeedbackKind kind;
  final String message;
  final String? contactEmail;
  final String? contextLabel;
}

/// Menetapkan status hasil pengiriman umpan balik.
enum FeedbackResultState { sent, unavailable, invalid }

/// Menyimpan hasil pengiriman umpan balik beserta pesan statusnya.
class FeedbackResult {
  /// Membuat hasil kiriman dengan state dan pesan yang jelas.
  const FeedbackResult({required this.state, this.message = ''});

  final FeedbackResultState state;
  final String message;

  /// Menandakan kiriman benar-benar diterima backend.
  bool get isSent => state == FeedbackResultState.sent;
}

/// Antarmuka pengiriman umpan balik dan report problem.
abstract interface class FeedbackPort {
  /// Mengirim umpan balik pengguna ke backend.
  Future<FeedbackResult> submit(FeedbackSubmission submission);
}

/// Adapter yang menyatakan pengiriman umpan balik belum tersedia.
class UnavailableFeedbackPort implements FeedbackPort {
  /// Membuat adapter dengan pesan status yang jelas.
  const UnavailableFeedbackPort();

  static const _message = 'Feedback is not available yet.';

  /// Mengembalikan state belum tersedia tanpa mengklaim terkirim.
  @override
  Future<FeedbackResult> submit(FeedbackSubmission submission) async =>
      const FeedbackResult(
        state: FeedbackResultState.unavailable,
        message: _message,
      );
}
