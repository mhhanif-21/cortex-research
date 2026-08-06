"""
tests/test_llm_provider_port.py
================================
Unit test untuk ReportGenerationPort, FakeLlmProvider, dan ReplayLlmProvider (S5-T03).

Semua test bersifat pure unit — tidak ada network call, tidak ada API key,
tidak ada quota usage (AID-016 §6: "CI never uses production data or provider quota").

TC-001 : Replay deterministik — output hash sama untuk input fixture yang sama
TC-002 : Schema-invalid output dikembalikan sebagai LlmResponse (downstream validator yang reject)
TC-003 : Timeout mapped ke LlmError(TIMEOUT, retryable=True)
TC-004 : Quota exhausted mapped ke LlmError(QUOTA_EXHAUSTED, retryable=False), no fallback
TC-005 : FakeLlmProvider tidak melakukan network call (default test env)

Referensi:
- AID-016 §5  : Replay mismatch → diagnostic finding, bukan silent update
- AID-016 §6  : CI tidak menggunakan live quota
- AID-003 §5  : Error taxonomy
- IC-LLM-001  : No fallback, bounded retry
- SA-004       : No secret/CoT di log
"""

import asyncio
import json
import tempfile
from pathlib import Path
from typing import Optional
from uuid import uuid4

import pytest

from compute_worker.domain.llm_port import (
    LlmCallContext,
    LlmError,
    LlmErrorCode,
    LlmRequest,
    LlmResponse,
    ReportGenerationPort,
    is_retryable,
    is_terminal,
)
from compute_worker.adapters.fake_llm_provider import (
    FakeLlmProvider,
    ReplayLlmProvider,
    _load_fixture,
    _fixture_to_result,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_context(
    node_id: str = "1_plan",
    fixture_id: Optional[str] = "success_plan_v1",
) -> LlmCallContext:
    return LlmCallContext(
        run_id=uuid4(),
        job_id=uuid4(),
        node_id=node_id,
        call_id=uuid4(),
        tenant_id=uuid4(),
        user_id=uuid4(),
        attempt=1,
        prompt_version="plan-v1.0",
        model_version="gemini-1.5-flash",
        schema_version="1.0",
        input_hash="sha256:" + "a" * 64,
        fixture_id=fixture_id,
    )


def _make_request(
    fixture_id: Optional[str] = "success_plan_v1",
    system_instruction: str = "Analyze this paper.",
    user_content: str = "Paper content here.",
) -> LlmRequest:
    return LlmRequest(
        system_instruction=system_instruction,
        user_content=user_content,
        schema_id="research-plan-output",
        schema_version="1.0",
        context=_make_context(fixture_id=fixture_id),
    )


def _get_fixtures_dir() -> Path:
    """
    Resolve fixtures directory dari posisi test file.

    Inside Docker: test file di /app/tests/, fixtures di /app/src/compute_worker/adapters/fixtures/
    Di host:       test file di compute-worker/tests/, fixtures di compute-worker/src/compute_worker/adapters/fixtures/
    """
    # __file__ = /app/tests/test_llm_provider_port.py (Docker)
    #           atau compute-worker/tests/test_llm_provider_port.py (host)
    test_dir = Path(__file__).parent          # /app/tests atau compute-worker/tests
    app_root = test_dir.parent                # /app atau compute-worker
    return app_root / "src" / "compute_worker" / "adapters" / "fixtures"


# ---------------------------------------------------------------------------
# TC-001: Replay deterministik
# ---------------------------------------------------------------------------

class TestReplayDeterminism:
    """TC-001: Output hash harus sama untuk fixture yang sama (deterministik)."""

    @pytest.mark.asyncio
    async def test_same_fixture_produces_same_output_hash(self):
        """TC-001: Dua call dengan fixture_id sama harus menghasilkan output_hash identik."""
        provider = FakeLlmProvider(fixtures_dir=_get_fixtures_dir())
        req = _make_request(fixture_id="success_plan_v1")

        result1 = await provider.generate(req)
        result2 = await provider.generate(req)

        assert isinstance(result1, LlmResponse), f"Expected LlmResponse, got {type(result1)}"
        assert isinstance(result2, LlmResponse), f"Expected LlmResponse, got {type(result2)}"
        assert result1.output_hash == result2.output_hash, (
            "Output hash tidak deterministik untuk fixture yang sama"
        )

    @pytest.mark.asyncio
    async def test_replay_provider_same_fixture_same_hash(self):
        """TC-001: ReplayLlmProvider juga deterministik untuk fixture yang sama."""
        provider = ReplayLlmProvider(fixtures_dir=_get_fixtures_dir())
        req = _make_request(fixture_id="success_plan_v1")

        result1 = await provider.generate(req)
        result2 = await provider.generate(req)

        assert isinstance(result1, LlmResponse)
        assert isinstance(result2, LlmResponse)
        assert result1.output_hash == result2.output_hash

    @pytest.mark.asyncio
    async def test_different_fixtures_produce_different_hashes(self):
        """TC-001: Fixture berbeda harus menghasilkan output text berbeda."""
        provider = FakeLlmProvider(fixtures_dir=_get_fixtures_dir())

        result_success = await provider.generate(_make_request(fixture_id="success_plan_v1"))
        result_invalid = await provider.generate(_make_request(fixture_id="invalid_schema_plan_v1"))

        assert isinstance(result_success, LlmResponse)
        assert isinstance(result_invalid, LlmResponse)
        # Dua fixture berbeda harus menghasilkan text yang berbeda
        assert result_success.raw_text != result_invalid.raw_text

    @pytest.mark.asyncio
    async def test_output_hash_is_sha256_format(self):
        """TC-001: output_hash harus format 'sha256:{hex64}'."""
        provider = FakeLlmProvider(fixtures_dir=_get_fixtures_dir())
        result = await provider.generate(_make_request(fixture_id="success_plan_v1"))

        assert isinstance(result, LlmResponse)
        assert result.output_hash.startswith("sha256:")
        hex_part = result.output_hash[len("sha256:"):]
        assert len(hex_part) == 64
        assert all(c in "0123456789abcdef" for c in hex_part)

    @pytest.mark.asyncio
    async def test_replay_mismatch_detected_when_expected_hash_provided(self):
        """TC-001: Jika fixture punya expected_input_hash dan tidak cocok → LlmError(VALIDATION_ERROR)."""
        # Buat temp fixture dengan expected_input_hash
        fixture_data = {
            "_fixture_meta": {
                "fixture_id": "hash_check_test",
                "scenario": "success",
                "latency_ms": 100,
                "provider_simulated": "fake",
                "finish_reason": "stop",
                "expected_input_hash": "sha256:" + "b" * 64,  # hash yang tidak akan cocok
            },
            "response_text": "test response",
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            fixture_file = tmp_path / "fixture_hash_check_test.json"
            fixture_file.write_text(json.dumps(fixture_data))

            provider = ReplayLlmProvider(fixtures_dir=tmp_path)
            req = _make_request(fixture_id="hash_check_test")
            # input_hash di request akan berbeda dari expected_input_hash di fixture

            result = await provider.generate(req)

        assert isinstance(result, LlmError)
        assert result.code == LlmErrorCode.VALIDATION_ERROR


# ---------------------------------------------------------------------------
# TC-002: Invalid schema output dikembalikan sebagai LlmResponse
# ---------------------------------------------------------------------------

class TestInvalidSchemaOutput:
    """TC-002: Provider mengembalikan LlmResponse meski output tidak valid schema."""

    @pytest.mark.asyncio
    async def test_invalid_schema_fixture_returns_llm_response_not_error(self):
        """
        TC-002: Fixture invalid_schema_plan mengembalikan LlmResponse.

        Per IC-LLM-001: schema validation terjadi SETELAH provider response,
        bukan di dalam provider. Provider tidak tahu apakah output valid atau tidak.
        Downstream node handler + validate_structured_output tool yang memutuskan.
        """
        provider = FakeLlmProvider(fixtures_dir=_get_fixtures_dir())
        req = _make_request(fixture_id="invalid_schema_plan_v1")

        result = await provider.generate(req)

        assert isinstance(result, LlmResponse), (
            "Provider harus mengembalikan LlmResponse meski output tidak valid schema. "
            "Downstream validator yang menolak."
        )

    @pytest.mark.asyncio
    async def test_invalid_schema_response_schema_validated_is_false(self):
        """TC-002: schema_validated harus False saat baru keluar dari provider."""
        provider = FakeLlmProvider(fixtures_dir=_get_fixtures_dir())
        req = _make_request(fixture_id="invalid_schema_plan_v1")

        result = await provider.generate(req)

        assert isinstance(result, LlmResponse)
        assert result.schema_validated is False, (
            "schema_validated harus False saat pertama kali diterima dari provider. "
            "Node handler yang menjalankan validate_structured_output tool."
        )

    @pytest.mark.asyncio
    async def test_invalid_schema_response_has_raw_text(self):
        """TC-002: response_text dari fixture invalid schema tidak kosong."""
        provider = FakeLlmProvider(fixtures_dir=_get_fixtures_dir())
        req = _make_request(fixture_id="invalid_schema_plan_v1")

        result = await provider.generate(req)

        assert isinstance(result, LlmResponse)
        assert result.raw_text, "raw_text tidak boleh kosong untuk scenario invalid_schema_output"


# ---------------------------------------------------------------------------
# TC-003: Timeout mapped ke LlmError TIMEOUT retryable
# ---------------------------------------------------------------------------

class TestTimeoutError:
    """TC-003: Fixture timeout harus menghasilkan LlmError(TIMEOUT, retryable=True)."""

    @pytest.mark.asyncio
    async def test_timeout_fixture_returns_llm_error(self):
        """TC-003: Fixture timeout menghasilkan LlmError, bukan LlmResponse."""
        provider = FakeLlmProvider(fixtures_dir=_get_fixtures_dir())
        req = _make_request(fixture_id="timeout_v1")

        result = await provider.generate(req)

        assert isinstance(result, LlmError), (
            f"Fixture timeout harus menghasilkan LlmError, bukan {type(result)}"
        )

    @pytest.mark.asyncio
    async def test_timeout_error_code_is_timeout(self):
        """TC-003: Error code harus TIMEOUT."""
        provider = FakeLlmProvider(fixtures_dir=_get_fixtures_dir())
        req = _make_request(fixture_id="timeout_v1")

        result = await provider.generate(req)

        assert isinstance(result, LlmError)
        assert result.code == LlmErrorCode.TIMEOUT

    @pytest.mark.asyncio
    async def test_timeout_error_is_retryable(self):
        """TC-003: TIMEOUT harus retryable=True (AID-003 §5)."""
        provider = FakeLlmProvider(fixtures_dir=_get_fixtures_dir())
        req = _make_request(fixture_id="timeout_v1")

        result = await provider.generate(req)

        assert isinstance(result, LlmError)
        assert result.retryable is True, "TIMEOUT harus retryable=True per AID-003 §5"

    def test_timeout_retryable_in_taxonomy(self):
        """TC-003: is_retryable(TIMEOUT) harus True di taxonomy."""
        assert is_retryable(LlmErrorCode.TIMEOUT) is True

    def test_timeout_not_terminal_in_taxonomy(self):
        """TC-003: is_terminal(TIMEOUT) harus False."""
        assert is_terminal(LlmErrorCode.TIMEOUT) is False


# ---------------------------------------------------------------------------
# TC-004: Quota exhausted mapped ke LlmError QUOTA_EXHAUSTED, no fallback
# ---------------------------------------------------------------------------

class TestQuotaExhausted:
    """TC-004: QUOTA_EXHAUSTED — tidak retryable, tidak ada fallback provider."""

    @pytest.mark.asyncio
    async def test_quota_fixture_returns_llm_error(self):
        """TC-004: Fixture quota_exhausted menghasilkan LlmError."""
        provider = FakeLlmProvider(fixtures_dir=_get_fixtures_dir())
        req = _make_request(fixture_id="quota_exhausted_v1")

        result = await provider.generate(req)

        assert isinstance(result, LlmError)

    @pytest.mark.asyncio
    async def test_quota_error_code_is_quota_exhausted(self):
        """TC-004: Error code harus QUOTA_EXHAUSTED."""
        provider = FakeLlmProvider(fixtures_dir=_get_fixtures_dir())
        req = _make_request(fixture_id="quota_exhausted_v1")

        result = await provider.generate(req)

        assert isinstance(result, LlmError)
        assert result.code == LlmErrorCode.QUOTA_EXHAUSTED

    @pytest.mark.asyncio
    async def test_quota_error_is_not_retryable(self):
        """TC-004: QUOTA_EXHAUSTED harus retryable=False — fail closed (IC-LLM-001)."""
        provider = FakeLlmProvider(fixtures_dir=_get_fixtures_dir())
        req = _make_request(fixture_id="quota_exhausted_v1")

        result = await provider.generate(req)

        assert isinstance(result, LlmError)
        assert result.retryable is False, (
            "QUOTA_EXHAUSTED harus retryable=False. "
            "Tidak ada retry untuk run ini dan tidak ada fallback provider (IC-LLM-001, CDR-S5-001)."
        )

    def test_quota_exhausted_not_retryable_in_taxonomy(self):
        """TC-004: is_retryable(QUOTA_EXHAUSTED) harus False di taxonomy."""
        assert is_retryable(LlmErrorCode.QUOTA_EXHAUSTED) is False

    def test_quota_exhausted_is_terminal_in_taxonomy(self):
        """TC-004: is_terminal(QUOTA_EXHAUSTED) harus True di taxonomy."""
        assert is_terminal(LlmErrorCode.QUOTA_EXHAUSTED) is True

    def test_no_fallback_policy_documented(self):
        """
        TC-004: Verifikasi bahwa ReportGenerationPort tidak memiliki fallback.

        FakeLlmProvider tidak memiliki method fallback() atau secondary provider.
        Ini membuktikan tidak ada fallback di port layer (IC-LLM-001, CDR-S5-001).
        """
        provider = FakeLlmProvider(fixtures_dir=_get_fixtures_dir())
        assert not hasattr(provider, "fallback_provider"), (
            "ReportGenerationPort tidak boleh memiliki fallback_provider (IC-LLM-001)"
        )
        assert not hasattr(provider, "fallback"), (
            "ReportGenerationPort tidak boleh memiliki method fallback() (IC-LLM-001)"
        )


# ---------------------------------------------------------------------------
# TC-005: No live network call di default test environment
# ---------------------------------------------------------------------------

class TestNoLiveNetwork:
    """TC-005: FakeLlmProvider tidak boleh melakukan network call."""

    @pytest.mark.asyncio
    async def test_fake_provider_has_no_network_socket(self):
        """
        TC-005: FakeLlmProvider tidak memiliki atribut yang mengindikasikan
        HTTP client atau network connection.

        Ini membuktikan bahwa provider murni berbasis file/memori,
        bukan HTTP client (AID-016 §6).
        """
        provider = FakeLlmProvider(fixtures_dir=_get_fixtures_dir())

        # Provider tidak boleh memiliki HTTP client attributes
        http_attrs = ["_client", "_session", "_http", "client", "session", "httpx", "aiohttp"]
        for attr in http_attrs:
            assert not hasattr(provider, attr), (
                f"FakeLlmProvider tidak boleh memiliki attribute {attr!r} "
                "(mengindikasikan network dependency)"
            )

    @pytest.mark.asyncio
    async def test_fake_provider_is_subclass_of_port(self):
        """TC-005: FakeLlmProvider harus implement ReportGenerationPort."""
        provider = FakeLlmProvider(fixtures_dir=_get_fixtures_dir())
        assert isinstance(provider, ReportGenerationPort)

    @pytest.mark.asyncio
    async def test_replay_provider_is_subclass_of_port(self):
        """TC-005: ReplayLlmProvider harus implement ReportGenerationPort."""
        provider = ReplayLlmProvider(fixtures_dir=_get_fixtures_dir())
        assert isinstance(provider, ReportGenerationPort)

    @pytest.mark.asyncio
    async def test_fake_provider_works_without_env_vars(self):
        """
        TC-005: FakeLlmProvider tidak memerlukan environment variable apapun.

        Tidak perlu GEMINI_API_KEY, GOOGLE_API_KEY, atau credential lain.
        Ini membuktikan CI bisa berjalan tanpa credential (AID-016 §6).
        """
        import os
        # Pastikan tidak ada GEMINI_API_KEY yang dibutuhkan
        original = os.environ.pop("GEMINI_API_KEY", None)
        try:
            provider = FakeLlmProvider(fixtures_dir=_get_fixtures_dir())
            req = _make_request(fixture_id="success_plan_v1")
            result = await provider.generate(req)
            assert isinstance(result, LlmResponse)
        finally:
            if original is not None:
                os.environ["GEMINI_API_KEY"] = original

    @pytest.mark.asyncio
    async def test_security_blocked_fixture_returns_error(self):
        """TC-005 (bonus): Fixture prompt injection menghasilkan SECURITY_BLOCKED error."""
        provider = FakeLlmProvider(fixtures_dir=_get_fixtures_dir())
        req = _make_request(fixture_id="prompt_injection_attempt_v1")

        result = await provider.generate(req)

        assert isinstance(result, LlmError)
        assert result.code == LlmErrorCode.SECURITY_BLOCKED
        assert result.retryable is False


# ---------------------------------------------------------------------------
# Test error taxonomy
# ---------------------------------------------------------------------------

class TestErrorTaxonomy:
    """Test lengkap untuk AID-003 §5 error taxonomy."""

    def test_rate_limited_is_retryable(self):
        assert is_retryable(LlmErrorCode.RATE_LIMITED) is True

    def test_timeout_is_retryable(self):
        assert is_retryable(LlmErrorCode.TIMEOUT) is True

    def test_upstream_5xx_is_retryable(self):
        assert is_retryable(LlmErrorCode.UPSTREAM_5XX) is True

    def test_validation_error_not_retryable(self):
        assert is_retryable(LlmErrorCode.VALIDATION_ERROR) is False

    def test_quota_exhausted_not_retryable(self):
        assert is_retryable(LlmErrorCode.QUOTA_EXHAUSTED) is False

    def test_security_blocked_not_retryable(self):
        assert is_retryable(LlmErrorCode.SECURITY_BLOCKED) is False

    def test_unknown_not_retryable(self):
        """UNKNOWN harus reconcile dulu sebelum retry — tidak auto-retryable."""
        assert is_retryable(LlmErrorCode.UNKNOWN) is False

    def test_quota_exhausted_is_terminal(self):
        assert is_terminal(LlmErrorCode.QUOTA_EXHAUSTED) is True

    def test_security_blocked_is_terminal(self):
        assert is_terminal(LlmErrorCode.SECURITY_BLOCKED) is True

    def test_llm_error_from_code_timeout(self):
        err = LlmError.from_code(LlmErrorCode.TIMEOUT, "timeout occurred")
        assert err.code == LlmErrorCode.TIMEOUT
        assert err.retryable is True
        assert err.message == "timeout occurred"

    def test_llm_error_from_code_quota(self):
        err = LlmError.from_code(LlmErrorCode.QUOTA_EXHAUSTED, "quota exceeded")
        assert err.code == LlmErrorCode.QUOTA_EXHAUSTED
        assert err.retryable is False


# ---------------------------------------------------------------------------
# Test LlmRequest.compute_input_hash
# ---------------------------------------------------------------------------

class TestInputHash:
    """Test determinism hash untuk input."""

    def test_same_input_same_hash(self):
        """Hash harus deterministik untuk input yang sama."""
        req1 = _make_request(system_instruction="Analyze.", user_content="Paper A")
        req2 = _make_request(system_instruction="Analyze.", user_content="Paper A")
        assert req1.compute_input_hash() == req2.compute_input_hash()

    def test_different_content_different_hash(self):
        """Input berbeda harus menghasilkan hash berbeda."""
        req1 = _make_request(system_instruction="Analyze.", user_content="Paper A")
        req2 = _make_request(system_instruction="Analyze.", user_content="Paper B")
        assert req1.compute_input_hash() != req2.compute_input_hash()

    def test_hash_format_is_sha256(self):
        req = _make_request()
        h = req.compute_input_hash()
        assert h.startswith("sha256:")
        assert len(h[len("sha256:"):]) == 64

    def test_different_schema_version_different_hash(self):
        """Perubahan schema_version harus mengubah hash."""
        ctx1 = LlmCallContext(
            run_id=uuid4(), job_id=uuid4(), node_id="1_plan", call_id=uuid4(),
            tenant_id=uuid4(), user_id=uuid4(), attempt=1,
            prompt_version="v1", model_version="gemini", schema_version="1.0",
            input_hash="", fixture_id=None,
        )
        ctx2 = LlmCallContext(
            run_id=uuid4(), job_id=uuid4(), node_id="1_plan", call_id=uuid4(),
            tenant_id=uuid4(), user_id=uuid4(), attempt=1,
            prompt_version="v1", model_version="gemini", schema_version="2.0",
            input_hash="", fixture_id=None,
        )
        req1 = LlmRequest("sys", "content", "schema-id", "1.0", ctx1)
        req2 = LlmRequest("sys", "content", "schema-id", "2.0", ctx2)
        assert req1.compute_input_hash() != req2.compute_input_hash()
