"""Pembangun request dan pemanggil stage LLM untuk format laporan produksi."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping

from compute_worker.service.report_formats.schema_registry import schema_id_for_stage

FORMAT_PROMPT_VERSION = "v1.0"


def _prompt_hash(
    *, stage: str, prompt_id: str, system_instruction: str, output_schema_id: str
) -> str:
    """Menghitung hash deterministik satu bundel instruksi tepercaya."""

    canonical = json.dumps(
        {
            "stage": stage,
            "prompt_id": prompt_id,
            "prompt_version": FORMAT_PROMPT_VERSION,
            "system_instruction": system_instruction,
            "output_schema_id": output_schema_id,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return f"sha256:{hashlib.sha256(canonical).hexdigest()}"


def build_format_request(
    *,
    stage: str,
    pipeline_version: str,
    prompt_id: str,
    system_instruction: str,
    user_content: str,
) -> dict[str, object]:
    """Menyusun envelope request stage format yang kompatibel dengan transport v2."""

    output_schema_id = schema_id_for_stage(stage)
    return {
        "stage": stage,
        "pipeline_version": pipeline_version,
        "trusted_prompt": {
            "system_instruction": system_instruction,
            "prompt_id": prompt_id,
            "prompt_version": FORMAT_PROMPT_VERSION,
            "prompt_hash": _prompt_hash(
                stage=stage,
                prompt_id=prompt_id,
                system_instruction=system_instruction,
                output_schema_id=output_schema_id,
            ),
            "output_schema_id": output_schema_id,
        },
        "untrusted_input": {"prompt_text": user_content},
    }


async def invoke_format_stage(
    *,
    provider: Any,
    stage: str,
    pipeline_version: str,
    prompt_id: str,
    prompt: tuple[str, str, Mapping[str, object]],
    validator: Any,
) -> Any:
    """Memanggil satu stage format lewat provider route yang sudah dibekukan."""

    system_instruction, user_content, _schema = prompt
    request_payload = build_format_request(
        stage=stage,
        pipeline_version=pipeline_version,
        prompt_id=prompt_id,
        system_instruction=system_instruction,
        user_content=user_content,
    )
    return await provider.invoke(
        stage=stage, request_payload=request_payload, validator=validator
    )


__all__ = [
    "FORMAT_PROMPT_VERSION",
    "build_format_request",
    "invoke_format_stage",
]
