"""Regresi pengambilan gambar produksi terhadap redirect, ukuran, MIME, dan decode."""

from io import BytesIO

import pytest
from PIL import Image

from compute_worker.integration.controlled_image_fetch import ControlledImageFetcher, decode_image

SOURCE = "https://arxiv.org/html/2601.00001v1"
ASSET = "https://arxiv.org/html/2601.00001v1/figure.png"


def png():
    """Membuat raster PNG sah untuk menguji decoder produksi."""
    output = BytesIO()
    with Image.new("RGB", (16, 16), "white") as image:
        image.save(output, format="PNG")
    return output.getvalue()


class Response(BytesIO):
    """Respons stream pada batas transport; logika fetch tetap milik produksi."""

    def __init__(self, body, *, status=200, headers=None):
        """Menetapkan body stream dan metadata HTTP yang diterima fetcher."""
        super().__init__(body)
        self.status = status
        self.headers = headers if headers is not None else {"Content-Type": "image/png"}


def fetcher(responses, *, max_bytes=1024):
    """Mencatat URL transport agar redirect asing terbukti tidak pernah diakses."""
    visited = []

    def open_response(request, *, timeout):
        """Mengembalikan respons eksternal yang telah ditentukan skenario."""
        assert timeout > 0
        visited.append(request.full_url)
        return responses.pop(0)

    return ControlledImageFetcher(max_bytes=max_bytes, opener=open_response), visited


@pytest.mark.parametrize("length_header", [False, True])
def test_valid_image_is_decoded_and_labeled_as_jpeg(length_header):
    """PNG sah berubah menjadi byte JPEG dengan MIME yang cocok."""
    payload = png()
    headers = {"Content-Type": "image/png"}
    if length_header:
        headers["Content-Length"] = str(len(payload))
    fetch, _ = fetcher([Response(payload, headers=headers)])
    result, mime = fetch.fetch(ASSET, SOURCE)
    assert mime == "image/jpeg"
    with Image.open(BytesIO(result)) as image:
        assert image.format == "JPEG" and image.size == (16, 16)


@pytest.mark.parametrize("headers,body", [
    ({"Content-Type": "image/png", "Content-Length": "1025"}, png()),
    ({"Content-Type": "image/png"}, b"x" * 1025),
    ({"Content-Type": "image/png"}, b""),
    ({"Content-Type": "text/html"}, b"<html>error</html>"),
    ({"Content-Type": "image/jpeg"}, png()),
    ({"Content-Type": "image/png"}, b"broken raster"),
    ({"Content-Type": "image/png", "Content-Length": "1000"}, png()),
])
def test_invalid_image_never_becomes_a_jpeg(headers, body):
    """Ukuran, stream kosong, MIME salah, dan decode invalid ditolak sebelum aset disimpan."""
    fetch, _ = fetcher([Response(body, headers=headers)])
    with pytest.raises((ValueError, OSError)):
        fetch.fetch(ASSET, SOURCE)


def test_redirect_is_checked_before_every_new_request():
    """Redirect lokal boleh diikuti dan redirect asing dihentikan sebelum akses host itu."""
    responses = [Response(b"", status=302, headers={"Location": "/image-2"}),
                 Response(b"", status=302, headers={"Location": "https://foreign.example/image"})]
    fetch, visited = fetcher(responses)
    with pytest.raises(ValueError, match="trusted source host"):
        fetch.fetch(ASSET, SOURCE)
    assert visited == [ASSET, "https://arxiv.org/image-2"]


def test_same_host_redirect_and_exact_byte_limit_succeed():
    """Batas byte inklusif menerima body tepat di batas dan redirect host sama."""
    body = png() + b"\0" * (1024 - len(png()))
    fetch, visited = fetcher([Response(b"", status=302, headers={"Location": "/safe"}), Response(body)])
    assert fetch.fetch(ASSET, SOURCE)[1] == "image/jpeg"
    assert visited[-1] == "https://arxiv.org/safe"


def test_redirect_loop_has_finite_hop_budget():
    """Rangkaian redirect tidak dapat memulai request ketujuh."""
    fetch, visited = fetcher([Response(b"", status=302, headers={"Location": "/again"}) for _ in range(6)])
    with pytest.raises(ValueError, match="redirect limit"):
        fetch.fetch(ASSET, SOURCE)
    assert len(visited) == 6


def test_dimension_guard_runs_before_image_load(monkeypatch):
    """Dimensi berlebihan ditolak sebelum decoder mengalokasikan piksel penuh."""
    import compute_worker.integration.controlled_image_fetch as module
    monkeypatch.setattr(module, "MAX_IMAGE_PIXELS", 100)
    with pytest.raises(ValueError, match="dimensions"):
        decode_image(png(), "image/png", max_bytes=1024)


def test_stream_deadline_is_checked_without_content_length(monkeypatch):
    """Stream lambat tanpa header panjang tetap dibatasi oleh deadline keseluruhan."""
    import compute_worker.integration.controlled_image_fetch as module
    ticks = iter((0, 0, 16))
    monkeypatch.setattr(module, "monotonic", lambda: next(ticks))
    fetch, _ = fetcher([Response(png())])
    with pytest.raises(TimeoutError, match="deadline"):
        fetch.fetch(ASSET, SOURCE)


@pytest.mark.asyncio
async def test_active_loader_skips_bad_visual_and_namespaces_attempt_assets():
    """Loader produksi melewati satu gambar rusak dan memisahkan aset antar attempt."""
    from dataclasses import replace
    from types import SimpleNamespace
    from uuid import uuid4
    from compute_worker.integration.v2_normalized_paper_loader import AsyncpgV2NormalizedPaperLoader
    from compute_worker.service.html_paper_normalizer import AssetReference, SourcePosition, VisualRecord
    from test_pdf_visual_extraction import _paper

    visuals = tuple(VisualRecord(
        visual_id=f"figure-{index}", kind="figure", source_section_id="abstract", source_order=index,
        caption="Source figure", assets=(AssetReference(source_path=ASSET, asset_url=ASSET, status="approved"),),
        table_rows=(), has_inline_svg=False, source_position=SourcePosition(1, 0),
    ) for index in range(2))
    paper = replace(_paper(), visual_manifest=visuals, all_visuals=visuals)
    job = SimpleNamespace(id=uuid4(), attempt_count=1)
    fetch, _ = fetcher([Response(b"broken"), Response(png())])
    first = await AsyncpgV2NormalizedPaperLoader(None, image_fetcher=fetch)._attach_html_visuals(paper, job)
    assert len(first.visual_manifest) == 1
    assert first.visual_manifest[0].mime_type == "image/jpeg"
    fetch, _ = fetcher([Response(b"broken"), Response(png())])
    job.attempt_count = 2
    second = await AsyncpgV2NormalizedPaperLoader(None, image_fetcher=fetch)._attach_html_visuals(paper, job)
    assert first.visual_manifest[0].asset_hash == second.visual_manifest[0].asset_hash
    assert first.visual_manifest[0].asset_id != second.visual_manifest[0].asset_id
