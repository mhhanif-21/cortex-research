"""Pengambilan dan dekode raster arXiv dengan batas jaringan dan alokasi gambar."""

from __future__ import annotations

from io import BytesIO
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from PIL import Image

MAX_IMAGE_PIXELS = 16_000_000
_MIME_FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG", "image/gif": "GIF", "image/webp": "WEBP"}
_HOSTS = frozenset({"arxiv.org", "www.arxiv.org", "ar5iv.labs.arxiv.org"})


class _NoRedirect(HTTPRedirectHandler):
    """Menyerahkan setiap redirect kepada pemeriksaan URL eksplisit sebelum request baru."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """Mencegah urllib mengikuti redirect secara otomatis."""
        return None


def validate_image_url(url: str, source_url: str) -> None:
    """Memastikan aset HTTPS tetap berada pada host sumber arXiv tepercaya."""
    asset, source = urlsplit(url), urlsplit(source_url)
    if (
        asset.scheme != "https" or asset.username is not None or asset.password is not None
        or asset.port not in (None, 443) or asset.hostname not in _HOSTS
        or asset.hostname != source.hostname
    ):
        raise ValueError("image URL is outside the trusted source host")


def decode_image(payload: bytes, content_type: str, *, max_bytes: int) -> bytes:
    """Mendekode raster yang sah dan menghasilkan JPEG yang sesuai MIME serta batas ukuran."""
    expected = _MIME_FORMATS.get(content_type)
    if expected is None:
        raise ValueError("unsupported image content type")
    with Image.open(BytesIO(payload)) as image:
        if image.format != expected or not 0 < image.width * image.height <= MAX_IMAGE_PIXELS:
            raise ValueError("image format or dimensions are invalid")
        image.load()
        with image.convert("RGB") as converted:
            output = BytesIO()
            converted.save(output, format="JPEG", quality=90)
    result = output.getvalue()
    if not result or len(result) > max_bytes:
        raise ValueError("decoded image exceeds asset limit")
    return result


class ControlledImageFetcher:
    """Mengambil satu gambar dengan pemeriksaan tiap hop, stream, MIME, dan dimensi."""

    def __init__(self, *, timeout_seconds: float = 15, max_bytes: int = 4 * 1024 * 1024, opener=None):
        """Menetapkan batas byte dan waktu untuk satu rangkaian pengambilan gambar."""
        if timeout_seconds <= 0 or max_bytes < 1024:
            raise ValueError("image limits must be positive")
        self.timeout_seconds, self.max_bytes = timeout_seconds, max_bytes
        self._opener = opener or build_opener(_NoRedirect()).open

    def fetch(self, url: str, source_url: str) -> tuple[bytes, str]:
        """Mengembalikan JPEG tervalidasi; respons gagal tidak menghasilkan aset."""
        deadline = monotonic() + self.timeout_seconds
        for hop in range(6):
            validate_image_url(url, source_url)
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise TimeoutError("image fetch deadline exceeded")
            request = Request(url, headers={"Accept": "image/*", "User-Agent": "cortex-research/2.0"})
            try:
                response = self._opener(request, timeout=remaining)
            except HTTPError as error:
                if error.code not in {301, 302, 303, 307, 308}:
                    raise
                response = error
            with response:
                status = int(getattr(response, "status", 200))
                if status in {301, 302, 303, 307, 308}:
                    location = response.headers.get("Location", "")
                    if not location or hop == 5:
                        raise ValueError("image redirect limit exceeded")
                    url = urljoin(url, location)
                    continue
                if status != 200:
                    raise ValueError("image response did not succeed")
                final_url = response.geturl() if hasattr(response, "geturl") else url
                validate_image_url(final_url, source_url)
                content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
                if content_type not in _MIME_FORMATS:
                    raise ValueError("unsupported image content type")
                length = response.headers.get("Content-Length")
                if length is not None and not 0 < int(length) <= self.max_bytes:
                    raise ValueError("image content length is invalid")
                chunks, total = [], 0
                while True:
                    chunk = response.read(min(64 * 1024, self.max_bytes + 1 - total))
                    if monotonic() > deadline:
                        raise TimeoutError("image fetch deadline exceeded")
                    if not chunk:
                        break
                    if not isinstance(chunk, bytes):
                        raise ValueError("image stream is invalid")
                    total += len(chunk)
                    if total > self.max_bytes:
                        raise ValueError("image exceeds asset limit")
                    chunks.append(chunk)
                payload = b"".join(chunks)
                if not payload or length is not None and len(payload) != int(length):
                    raise ValueError("image body is empty or truncated")
                return decode_image(payload, content_type, max_bytes=self.max_bytes), "image/jpeg"
        raise ValueError("image redirect limit exceeded")
