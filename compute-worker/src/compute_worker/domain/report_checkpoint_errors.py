"""Exception domain untuk kegagalan validasi checkpoint report."""

from __future__ import annotations


class CheckpointCorruptError(Exception):
    """
    Dilempar saat hash checkpoint tidak cocok dengan payload yang dimuat.

    Alasan business (AID-002 §2.1):
    Jika pointer menunjuk ke object yang hash/metadata-nya tidak cocok,
    job masuk kondisi CHECKPOINT_CORRUPT dan tidak boleh melanjutkan
    secara spekulatif — karena melanjutkan dari state yang corrupt bisa
    menyebabkan duplicate side effect atau laporan yang salah.
    """


class CheckpointMissingError(Exception):
    """Raised when an active checkpoint reference cannot be resolved.

    A missing pointer is not equivalent to a fresh run. Treating it as fresh
    could repeat provider calls or other side effects after storage loss.
    """


class CheckpointVersionMismatchError(Exception):
    """
    Dilempar saat versi schema checkpoint tidak kompatibel.

    Worker hanya boleh me-resume checkpoint yang memiliki migration function
    dan compatibility test tersedia (AID-002 §8: schema evolution).
    """
