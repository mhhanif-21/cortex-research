"""Adapter Studio pada transport dan fallback Gemini existing dengan ledger lokal."""

import os
import time
import asyncio
import json
from pydantic import ValidationError

from compute_worker.integration.gemini_stage_transport import GeminiStageHttpTransport
from compute_worker.service.gemini_stage_fallback import (
    GeminiStageFallbackClient, ProviderRequestBudget,
    GeminiProviderExhaustedError, GeminiProviderFatalError, GeminiProviderBudgetExceededError,
)


CHAT_MODELS = ("gemini-3.5-flash-lite",)
HEAVY_MODELS = ("gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite")
# Default pengembangan dan pilot tetap hemat; rute produksi dipasang eksplisit oleh production_provider.
MODELS = CHAT_MODELS
CHAT_STAGES = frozenset({"studio_chat"})


def validated_route(models) -> tuple[str, ...]:
    """Menghapus duplikat rute dan menolak tujuan model di luar daftar Studio yang didukung."""
    route = tuple(dict.fromkeys(models))
    if not route or set(route) - set(HEAVY_MODELS):
        raise ValueError("Studio model routes must use supported distinct Gemini destinations")
    return route


class StudioProvider:
    """Mencatat panggilan nyata tanpa menyimpan kredensial atau respons mentah provider."""

    def __init__(self, *, transport=None, api_key=None, max_calls=60, models=MODELS, chat_models=CHAT_MODELS,
                 clock=time.time, min_interval_seconds=0):
        """Mengikat transport existing, anggaran dan dua rute model: chat serta tahap berat."""
        key = api_key if api_key is not None else os.getenv("GEMINI_API_KEY", "")
        self.transport = transport or GeminiStageHttpTransport(api_key=key.strip().strip("\"'"))
        self.api_key = key.strip().strip("\"'")
        self.budget = ProviderRequestBudget(max_calls)
        self.clock = clock
        if not 0 <= min_interval_seconds <= 60:
            raise ValueError("Studio request interval must be between zero and sixty seconds")
        self.min_interval_seconds = min_interval_seconds
        self.last_request_at = 0.0
        self.models = validated_route(models)
        self.chat_models = validated_route(chat_models)
        self.ledger: list[dict] = []
        self.validation_errors: list[dict] = []
        self.cooldowns: dict[str, float] = {}
        self.failures: dict[str, int] = {}
        self.last_failure: dict = {}
        self.failure_kinds: dict[str, str] = {}

    async def invoke(self, stage, instruction, data, output_model, schema_id, *, check=None):
        """Menghasilkan objek tervalidasi melalui rute model sesuai tahap: chat ringan atau tahap berat."""
        validation_start = len(self.validation_errors)
        route = self.chat_models if stage in CHAT_STAGES else self.models
        available = tuple(model for model in route if self.cooldowns.get(model, 0) <= self.clock())
        if not available:
            raise GeminiProviderExhaustedError(())
        client = GeminiStageFallbackClient(
            transport=self.transport, api_key=self.api_key, live_approved=True,
            budget=self.budget, models=available, max_input_characters=230_000,
        )
        def validate(payload):
            """Mencatat lokasi kesalahan skema tanpa merekam nilai input atau rahasia."""
            try:
                parsed = output_model.model_validate(payload)
                if check is not None:
                    check(parsed)
                return parsed
            except ValidationError as error:
                self.validation_errors.append({"stage": stage, "errors": [
                    {"location": list(item["loc"]), "type": item["type"]} for item in error.errors()
                ]})
                raise
            except ValueError as error:
                self.validation_errors.append({"stage": stage, "errors": [{"type": "review_contract_invalid", "message": str(error)[:180]}]})
                raise
        for attempt in range(2):
            delay = self.last_request_at + self.min_interval_seconds - self.clock()
            if delay > 0:
                await asyncio.sleep(delay)
            self.last_request_at = self.clock()
            try:
                result = await client.invoke(stage=stage, request_payload={
                    "trusted_prompt": {"system_instruction": instruction, "output_schema_id": schema_id},
                    "untrusted_input": data,
                }, validator=validate)
            except (GeminiProviderExhaustedError, GeminiProviderFatalError, GeminiProviderBudgetExceededError) as error:
                self.last_failure = dict(getattr(self.transport, "last_error_details", {}))
                self._record(error.attempts)
                transient = isinstance(error, GeminiProviderExhaustedError) and error.attempts and all(
                    item.failure_kind in {"http_5xx", "timeout", "schema_invalid"} for item in error.attempts)
                if attempt or not transient:
                    raise
                corrections = self.validation_errors[validation_start:]
                if corrections and "prompt_text" in data:
                    data = dict(data, prompt_text=data["prompt_text"] + "\nCorrect the previous output contract failure:\n" + json.dumps(corrections[-1]))
                else:
                    data = dict(data, output_validation_errors=corrections[-1:] or None)
                await asyncio.sleep(2)
                continue
            self._record(result.attempts)
            return result.payload

    def _record(self, attempts):
        """Menghindari pengulangan model yang baru ditolak sambil mencatat bukti percobaan."""
        for attempt in attempts:
            self.ledger.append(attempt.model_dump(mode="json"))
            if attempt.failure_kind in {"http_429", "timeout", "http_5xx"}:
                self.failure_kinds[attempt.model] = attempt.failure_kind
                self.failures[attempt.model] = self.failures.get(attempt.model, 0) + 1
                self.cooldowns[attempt.model] = self.clock() + 120 * 2 ** min(self.failures[attempt.model] - 1, 4)
                retry_after = self.last_failure.get("retry_after_seconds")
                if attempt.failure_kind == "http_429" and isinstance(retry_after, (int, float)):
                    self.cooldowns[attempt.model] = self.clock() + max(1, retry_after) + 1
            elif attempt.status == "succeeded":
                self.failures[attempt.model] = 0
                self.cooldowns.pop(attempt.model, None)
                self.failure_kinds.pop(attempt.model, None)


def production_provider() -> StudioProvider:
    """Memakai rute produksi: chat hanya Flash-Lite, tahap berat berurutan 3.8, 3.6 lalu 3.5 Flash-Lite."""
    heavy = tuple(value.strip() for value in os.getenv(
        "FORMAT_STUDIO_MODELS", ",".join(HEAVY_MODELS)
    ).split(",") if value.strip())
    interval = float(os.getenv("FORMAT_STUDIO_MIN_REQUEST_INTERVAL_SECONDS", "12"))
    return StudioProvider(models=heavy, chat_models=CHAT_MODELS, min_interval_seconds=interval)
