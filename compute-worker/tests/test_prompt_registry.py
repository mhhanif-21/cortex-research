"""S5A-T07 prompt registry, hash, context, and redacted lineage tests."""

from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

from compute_worker.domain.llm_lineage import InMemoryLlmCallLogRepository
from compute_worker.domain.llm_port import LlmCallContext, LlmRequest
from compute_worker.domain.prompt_registry import PromptRegistry
from compute_worker.service.llm_call_logging import LlmCallLogger


def _context() -> LlmCallContext:
    return LlmCallContext(
        run_id=uuid4(),
        job_id=uuid4(),
        node_id="3_write",
        call_id=uuid4(),
        tenant_id=uuid4(),
        user_id=uuid4(),
        attempt=1,
        prompt_version="legacy-v0",
        model_version="gemini-test",
        schema_version="1.0",
        input_hash="sha256:" + "a" * 64,
    )


def test_registry_contains_all_normative_aid006_prompt_ids():
    registry = PromptRegistry()

    assert len(registry.all()) == 8
    assert {prompt.prompt_id for prompt in registry.all()} == {
        "report.plan_and_extract",
        "report.distill_keywords",
        "report.filter_candidate",
        "report.extract_tradeoff",
        "report.write_report",
        "report.evaluate_checklist",
        "report.repair_sections",
        "report.generate_signal",
    }


def test_prompt_hash_is_deterministic_and_covers_every_bundle_field():
    registry = PromptRegistry()
    prompt = registry.get("report.write_report")
    same = PromptRegistry().get("report.write_report")
    changed = replace(prompt, task_instruction=prompt.task_instruction + " Keep evidence refs.")

    assert prompt.prompt_hash == same.prompt_hash
    assert prompt.prompt_hash != changed.prompt_hash
    assert prompt.prompt_hash.startswith("sha256:")
    assert len(prompt.prompt_hash) == len("sha256:") + 64


def test_canonical_distill_keywords_id_resolves_and_noncanonical_alias_does_not():
    registry = PromptRegistry()

    prompt = registry.get("report.distill_keywords")

    assert prompt.prompt_id == "report.distill_keywords"
    try:
        registry.get("report.distill_search_keywords")
    except KeyError:
        pass
    else:
        raise AssertionError("non-canonical prompt ID must not remain registered")


def test_bind_context_carries_identity_without_prompt_text():
    prompt = PromptRegistry().get("report.write_report")
    bound = prompt.bind_context(_context())

    assert bound.prompt_id == prompt.prompt_id
    assert bound.prompt_version == prompt.prompt_version
    assert bound.prompt_hash == prompt.prompt_hash
    assert not hasattr(bound, "system_instruction")
    assert prompt.system_instruction not in repr(bound)


def test_plan_prompt_declares_payload_boundary_and_canonical_schema():
    prompt = PromptRegistry().get("1_plan")

    assert prompt.output_schema_ref == "research-plan-output@1.0"
    rendered = prompt.render_system_instruction()
    assert "canonical AID-004 data payload" in rendered
    assert "The top-level required fields are schema_id, schema_version" in rendered
    assert "Do not add fields outside this contract" in rendered
    assert "Do not generate run_id, job_id, input_hash, or output_hash" in rendered
    assert "canonical AID-004 envelope" not in rendered.split("[TASK_INSTRUCTION]", 1)[0]


def test_logger_persists_complete_registry_hash_and_not_raw_prompt():
    prompt = PromptRegistry().get("report.write_report")
    context = prompt.bind_context(_context())
    request = LlmRequest(
        system_instruction=prompt.render_system_instruction(),
        user_content="English paper content supplied as untrusted data.",
        schema_id="report-draft-output",
        schema_version="1.0",
        context=context,
    )
    repository = InMemoryLlmCallLogRepository()

    record = LlmCallLogger(repository).requested(request, provider="gemini")

    assert record.prompt_id == prompt.prompt_id
    assert record.prompt_version == prompt.prompt_version
    assert record.prompt_hash == prompt.prompt_hash
    assert prompt.system_instruction not in str(record.redacted_metadata)
    assert request.user_content not in str(record.redacted_metadata)
