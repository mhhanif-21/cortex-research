"""
adapters/fake_llm_provider.py
==============================
Deterministic fake dan replay provider untuk ReportGenerationPort.

PENTING — hanya untuk test dan CI:
  Provider ini TIDAK melakukan network call, TIDAK menggunakan API key,
  dan TIDAK mengkonsumsi quota. Ini memenuhi syarat AID-016 §6:
  "CI never uses production data or provider quota."

Dua implementasi tersedia:

1. FakeLlmProvider:
   Provider yang mengembalikan response berdasarkan fixture_id di context.
   Memuat fixture dari folder adapters/fixtures/ pada saat init atau on-demand.
   Cocok untuk unit test yang ingin mengontrol response secara eksplisit.

2. ReplayLlmProvider:
   Provider yang memuat fixture berdasarkan node_id + fixture_id, lalu
   memverifikasi input_hash cocok dengan hash yang tersimpan di fixture.
   Replay mismatch menghasilkan diagnostic LlmError (VALIDATION_ERROR),
   bukan silent update — sesuai AID-016 §5.

Fixture format:
   File JSON di adapters/fixtures/ dengan struktur:
   - _fixture_meta: metadata skenario
   - response_text: None jika error, string jika success
   Fixture ID → filename mapping: "fixture_{fixture_id}.json"

Referensi:
- AID-016 §5   : Replay mismatch → diagnostic finding, bukan silent update
- AID-016 §6   : CI tidak menggunakan live quota
- AID-003 §5   : Error taxonomy dan retryability
- IC-LLM-001   : No fallback, bounded retry, schema validate every response
- SA-004        : No secret/prompt/CoT di log
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path
from typing import Dict, Optional, Union

from compute_worker.domain.llm_port import (
    LlmError,
    LlmErrorCode,
    LlmRequest,
    LlmResponse,
    ReportGenerationPort,
    is_retryable,
)

logger = logging.getLogger(__name__)

# Direktori default tempat fixture JSON disimpan
_FIXTURES_DIR = Path(__file__).parent / "fixtures"

# Mapping dari scenario string di fixture ke LlmErrorCode
_SCENARIO_TO_ERROR_CODE: Dict[str, LlmErrorCode] = {
    "timeout": LlmErrorCode.TIMEOUT,
    "quota_exhausted": LlmErrorCode.QUOTA_EXHAUSTED,
    "security_blocked": LlmErrorCode.SECURITY_BLOCKED,
    "validation_error": LlmErrorCode.VALIDATION_ERROR,
    "rate_limited": LlmErrorCode.RATE_LIMITED,
    "upstream_5xx": LlmErrorCode.UPSTREAM_5XX,
    "unsupported_input": LlmErrorCode.UNSUPPORTED_INPUT,
    "unknown": LlmErrorCode.UNKNOWN,
    "prompt_injection": LlmErrorCode.SECURITY_BLOCKED,
}


def _load_fixture(fixture_id: str, fixtures_dir: Path = _FIXTURES_DIR) -> dict:
    """
    Muat fixture JSON dari file berdasarkan fixture_id.

    Nama file: "fixture_{fixture_id}.json"

    Args:
        fixture_id   : ID fixture (misal "success_plan_v1").
        fixtures_dir : Direktori tempat fixture disimpan.

    Returns:
        Dict dari JSON fixture.

    Raises:
        FileNotFoundError : jika file fixture tidak ditemukan.
        ValueError        : jika JSON fixture tidak valid.
    """
    filepath = fixtures_dir / f"fixture_{fixture_id}.json"
    if not filepath.exists():
        raise FileNotFoundError(
            f"Fixture tidak ditemukan: {filepath}. "
            f"Pastikan file fixture_{{fixture_id}}.json ada di {fixtures_dir}."
        )
    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)


def _fixture_to_result(
    fixture: dict,
    request: LlmRequest,
) -> Union[LlmResponse, LlmError]:
    """
    Konversi fixture dict ke LlmResponse atau LlmError.

    Logika:
    - Jika scenario == "success" atau scenario == "invalid_schema_output":
      → LlmResponse (downstream validator yang memutuskan validitas)
    - Jika scenario adalah error scenario:
      → LlmError dengan code sesuai taxonomy

    Args:
        fixture : Dict fixture yang sudah dimuat.
        request : LlmRequest asal (untuk context, tidak dipakai untuk konten).

    Returns:
        LlmResponse atau LlmError sesuai skenario fixture.
    """
    meta = fixture.get("_fixture_meta", {})
    scenario = meta.get("scenario", "success")
    response_text = fixture.get("response_text")

    if scenario in ("success", "invalid_schema_output"):
        # Provider mengembalikan response — downstream yang memvalidasi schema
        # TC-002: provider tidak tahu apakah output valid untuk schema atau tidak
        text = response_text or ""
        return LlmResponse.from_text(
            raw_text=text,
            latency_ms=meta.get("latency_ms", 500),
            model=meta.get("provider_simulated", "fake-model"),
            finish_reason=meta.get("finish_reason", "stop"),
            schema_validated=False,  # belum divalidasi — tanggung jawab node handler
        )

    # Error scenarios — mapping ke LlmErrorCode
    error_code_str = meta.get("error_code", "UNKNOWN")
    try:
        error_code = LlmErrorCode(error_code_str)
    except ValueError:
        # Scenario string sebagai fallback
        error_code = _SCENARIO_TO_ERROR_CODE.get(scenario, LlmErrorCode.UNKNOWN)

    # SA-004: gunakan message yang sudah di-redact dari fixture, bukan dari request
    redacted_message = meta.get("error_message_redacted", f"Simulated error: {scenario}")

    return LlmError.from_code(code=error_code, message=redacted_message)


# ---------------------------------------------------------------------------
# FakeLlmProvider
# ---------------------------------------------------------------------------

class FakeLlmProvider(ReportGenerationPort):
    """
    Provider deterministik yang melayani response dari fixture berdasarkan
    context.fixture_id di LlmRequest.

    Tidak melakukan network call dan tidak butuh API key.
    Cocok untuk unit test yang ingin mengontrol response per call.

    CI harus selalu menggunakan FakeLlmProvider atau ReplayLlmProvider —
    bukan GeminiAdapter (AID-016 §6: "CI never uses production data or
    provider quota").

    Jika fixture_id tidak diset di context, FakeLlmProvider menggunakan
    default_fixture_id yang diberikan saat konstruksi.

    Args:
        default_fixture_id: Fixture ID default jika context.fixture_id None.
        fixtures_dir      : Override direktori fixture (untuk test).
    """

    def __init__(
        self,
        default_fixture_id: str = "success_plan_v1",
        fixtures_dir: Optional[Path] = None,
    ) -> None:
        self._default_fixture_id = default_fixture_id
        self._fixtures_dir = fixtures_dir or _FIXTURES_DIR
        # Cache fixture yang sudah dimuat untuk menghindari file I/O berulang
        self._cache: Dict[str, dict] = {}

    async def generate(
        self,
        request: LlmRequest,
    ) -> Union[LlmResponse, LlmError]:
        """
        Kembalikan response berdasarkan context.fixture_id atau default.

        Tidak ada network call. Tidak ada API key. Tidak ada quota usage.

        Args:
            request: LlmRequest. Hanya context.fixture_id yang digunakan
                     untuk memilih fixture; konten request diabaikan.

        Returns:
            LlmResponse atau LlmError sesuai skenario fixture.
        """
        fixture_id = request.context.fixture_id or self._default_fixture_id

        # Load fixture (dengan cache)
        if fixture_id not in self._cache:
            try:
                self._cache[fixture_id] = _load_fixture(fixture_id, self._fixtures_dir)
            except FileNotFoundError as exc:
                logger.warning(
                    "Fixture tidak ditemukan, kembalikan error UNKNOWN",
                    extra={"fixture_id": fixture_id},
                )
                return LlmError.from_code(
                    code=LlmErrorCode.UNKNOWN,
                    message=f"Fixture {fixture_id!r} tidak ditemukan di {self._fixtures_dir}",
                )

        fixture = self._cache[fixture_id]
        result = _fixture_to_result(fixture, request)

        logger.debug(
            "FakeLlmProvider: response dari fixture",
            extra={
                "fixture_id": fixture_id,
                "node_id": request.context.node_id,
                "run_id": str(request.context.run_id),
                "result_type": type(result).__name__,
                # SA-004: tidak log konten request/response
            },
        )
        return result


# ---------------------------------------------------------------------------
# ReplayLlmProvider
# ---------------------------------------------------------------------------

class ReplayLlmProvider(ReportGenerationPort):
    """
    Provider replay yang memverifikasi input_hash sebelum mengembalikan
    response dari fixture.

    Berbeda dengan FakeLlmProvider:
    - ReplayLlmProvider memverifikasi bahwa input_hash di request cocok
      dengan expected_input_hash di fixture (jika ada).
    - Mismatch menghasilkan LlmError(VALIDATION_ERROR) sebagai diagnostic
      finding — bukan silent pass (AID-016 §5).
    - Replay deterministik: response sama untuk input hash yang sama.

    Ini memastikan bahwa saat input berubah (misal prompt diubah atau
    paper content berubah), test gagal dengan pesan yang jelas, bukan
    silent golden update.

    Args:
        fixtures_dir: Override direktori fixture (untuk test).
    """

    def __init__(self, fixtures_dir: Optional[Path] = None) -> None:
        self._fixtures_dir = fixtures_dir or _FIXTURES_DIR
        self._cache: Dict[str, dict] = {}

    async def generate(
        self,
        request: LlmRequest,
    ) -> Union[LlmResponse, LlmError]:
        """
        Muat fixture berdasarkan context.fixture_id, verifikasi input_hash,
        lalu kembalikan response deterministik.

        Alur:
        1. Pastikan context.fixture_id diset (wajib untuk replay).
        2. Load fixture dari file.
        3. Jika fixture memiliki expected_input_hash: verifikasi cocok.
           Mismatch → LlmError(VALIDATION_ERROR) sebagai diagnostic.
        4. Kembalikan response sesuai skenario fixture.

        Args:
            request: LlmRequest. context.fixture_id wajib diset.

        Returns:
            LlmResponse atau LlmError. Jika input_hash mismatch,
            kembalikan LlmError(VALIDATION_ERROR) sebagai diagnostic.
        """
        fixture_id = request.context.fixture_id
        if not fixture_id:
            return LlmError.from_code(
                code=LlmErrorCode.VALIDATION_ERROR,
                message="ReplayLlmProvider membutuhkan context.fixture_id — tidak ada fixture yang dipilih",
            )

        # Load fixture (dengan cache)
        if fixture_id not in self._cache:
            try:
                self._cache[fixture_id] = _load_fixture(fixture_id, self._fixtures_dir)
            except FileNotFoundError:
                logger.error(
                    "Fixture tidak ditemukan untuk replay",
                    extra={"fixture_id": fixture_id},
                )
                return LlmError.from_code(
                    code=LlmErrorCode.UNKNOWN,
                    message=f"Replay fixture {fixture_id!r} tidak ditemukan",
                )

        fixture = self._cache[fixture_id]
        meta = fixture.get("_fixture_meta", {})

        # Verifikasi input_hash jika fixture menyediakan expected hash
        # AID-016 §5: mismatch → diagnostic finding, bukan silent pass
        expected_input_hash = meta.get("expected_input_hash")
        if expected_input_hash:
            actual_input_hash = request.compute_input_hash()
            if actual_input_hash != expected_input_hash:
                logger.warning(
                    "REPLAY_MISMATCH: input_hash tidak cocok dengan fixture",
                    extra={
                        "fixture_id": fixture_id,
                        "node_id": request.context.node_id,
                        "expected_prefix": expected_input_hash[:20],
                        "actual_prefix": actual_input_hash[:20],
                        # SA-004: tidak log konten request
                    },
                )
                return LlmError.from_code(
                    code=LlmErrorCode.VALIDATION_ERROR,
                    message=(
                        f"REPLAY_MISMATCH pada fixture {fixture_id!r}: "
                        "input_hash tidak cocok. Perubahan pada prompt atau input content "
                        "harus diikuti update fixture dengan review (AID-016 §5)."
                    ),
                )

        result = _fixture_to_result(fixture, request)

        logger.debug(
            "ReplayLlmProvider: replay dari fixture",
            extra={
                "fixture_id": fixture_id,
                "node_id": request.context.node_id,
                "run_id": str(request.context.run_id),
                "result_type": type(result).__name__,
            },
        )
        return result
