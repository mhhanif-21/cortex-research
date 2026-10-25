"""Pemeriksaan pelepasan snapshot provider pada sukses, gagal, deadline dan cancellation."""

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from compute_worker.service.attempt_budget import ReportAttemptExpired
from compute_worker.service.report_provider_session import report_provider_session


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["source", "prepare", "body", "timeout", "cancel_prepare", "cancel_body", "success"])
async def test_provider_session_releases_every_started_preparation(failure):
    """Resource dilepas sekali setelah prepare dimulai, termasuk ketika prepare dibatalkan."""
    events = []
    source = (object(), {})

    class Loader:
        """Port sumber yang mencatat batas sebelum snapshot provider disiapkan."""
        async def load(self, job):
            """Mengembalikan sumber atau kegagalan akuisisi jaringan."""
            events.append("source")
            if failure == "source":
                raise OSError("source unavailable")
            return source

    class Provider:
        """Port provider dengan tahap prepare dan release yang dapat diamati."""
        async def prepare_job(self, job):
            """Menyiapkan snapshot atau meneruskan gangguan provider."""
            events.append("prepare")
            if failure == "prepare":
                raise ValueError("invalid route")
            if failure == "cancel_prepare":
                raise asyncio.CancelledError()
        def release_job(self, job):
            """Melepas snapshot milik job yang sama tepat satu kali."""
            events.append("release")

    context = SimpleNamespace(deadline=datetime.now(timezone.utc) + timedelta(minutes=1))
    error = None
    try:
        async with report_provider_session(Loader(), Provider(), object(), context) as loaded:
            assert loaded is source
            events.append("body")
            if failure == "body":
                raise ValueError("generation rejected")
            if failure == "timeout":
                raise TimeoutError()
            if failure == "cancel_body":
                raise asyncio.CancelledError()
    except (Exception, asyncio.CancelledError) as exc:
        error = exc
    assert (error is None) == (failure == "success")
    assert events.count("release") == (0 if failure == "source" else 1)
    if failure != "source":
        assert events[-1] == "release"
    if failure.startswith("cancel"):
        assert isinstance(error, asyncio.CancelledError)


@pytest.mark.asyncio
async def test_expired_source_never_prepares_provider():
    """Sisa waktu habis setelah akuisisi tidak memulai snapshot atau panggilan provider."""
    class Loader:
        """Port sumber yang selesai ketika deadline sudah lewat."""
        async def load(self, job):
            """Mengembalikan sumber untuk pemeriksaan deadline sesudah akuisisi."""
            return object(), {}
    context = SimpleNamespace(deadline=datetime.now(timezone.utc) - timedelta(seconds=1))
    with pytest.raises(ReportAttemptExpired):
        async with report_provider_session(Loader(), object(), object(), context):
            pytest.fail("expired attempt entered provider work")
