"""Pipeline percobaan bertahap dengan repair dan kebijakan recovery menurut konteks."""

from uuid import uuid4
from datetime import datetime, timezone

from contracts.format_studio import FormatSpecification, StudioPlan
from compute_worker.service.gemini_stage_fallback import (
    GeminiProviderExhaustedError, GeminiProviderFatalError, GeminiProviderBudgetExceededError,
    GeminiInputTooLargeError,
)
from . import prompts
from .quality import validate_plan, report_findings, QUALITY_CONTRACT_VERSION
from .writing import write_section, write_section_batch, build_section_batches, WritingQualityError
from .rendering import render_report
from .storage import content_hash
from .document import build_document
from .references import bind_point_addresses
from .sources import SourceContextLimitError
from .semantic_review import review_report


class StudioPipeline:
    """Menyimpan tahap Studio selesai; generasi laporan biasa selalu membuat run baru."""

    def __init__(self, store, sources, provider):
        """Mengikat penyimpanan lokal, sumber dan provider nyata yang dapat diuji."""
        self.store = store
        self.sources = sources
        self.provider = provider

    async def generate(self, room: dict, paper_id: str, *, mode="studio", resume=False, specification_data=None, spec_version=None):
        """Menulis satu paper dan tidak menggabungkan sumber atau versi draft berbeda."""
        if mode not in {"studio", "report"} or (resume and mode != "studio"):
            raise ValueError("Only Studio generation can resume saved stages")
        source = self.sources.load(paper_id)
        specification = FormatSpecification.model_validate(specification_data or room["specification"])
        feedback = room.get("example_feedback", {}).get(paper_id) if mode == "studio" else None
        from persistence.studio_metadata import content_identity
        contents = content_identity(specification.model_dump(), source["source_hash"], feedback)
        identity = content_hash({"spec": specification.model_dump(), "source_hash": source["source_hash"], "feedback": feedback})
        run = room["runs"].get(room["active_run"]) if resume else None
        if run is not None and ((run["identity"] != identity and run.get("content_identity") != contents) or run["mode"] != "studio"):
            raise ValueError("Cannot resume a changed specification, source, or ordinary report")
        if run is None:
            previous = [value for value in room["runs"].values() if value["paper_id"] == paper_id and value["outputs"]]
            run = {"id": str(uuid4()), "identity": identity, "content_identity": contents, "mode": mode,
                   "quality_contract_version": QUALITY_CONTRACT_VERSION,
                   "created_at": datetime.now(timezone.utc).isoformat(), "source_hash": source["source_hash"],
                   "user_feedback": feedback,
                   "previous_run_id": max(previous, key=lambda value: value.get("created_at", ""))["id"] if previous and feedback else None,
                   "paper_id": paper_id, "spec_version": spec_version if spec_version is not None else room["spec_version"],
                   "status": "running", "plan": None, "outputs": [], "review": None,
                   "pending": [rule.id for rule in specification.sections], "repair_cycle": 0,
                   "repair_findings": [], "provider_attempts": [], "failure": None}
            room["runs"][run["id"]] = run
            if mode == "studio":
                room["active_run"] = run["id"]
                room.setdefault("preview_run_ids", []).append(run["id"])
        run.update(status="running", failure=None)
        room["state"] = "preview_running" if mode == "studio" else room["state"]
        ledger_start = len(self.provider.ledger)
        await self.store.checkpoint(room)
        try:
            await self._execute(room, run, specification, source)
        except (SourceContextLimitError, GeminiInputTooLargeError):
            run.update(status="failed_source", failure="SOURCE_CONTEXT_LIMIT")
            room["state"] = "drafting" if mode == "studio" else room["state"]
        except WritingQualityError as error:
            run.update(status="failed_quality", failure="writing_requirements_unmet",
                       quality_findings=[{"section_id": error.section_id, "issue": str(error)}])
            room["state"] = "drafting" if mode == "studio" else room["state"]
        except (GeminiProviderExhaustedError, GeminiProviderBudgetExceededError) as error:
            kinds = {attempt.failure_kind for attempt in error.attempts}
            quota = "http_429" in kinds or (not kinds and "http_429" in getattr(self.provider, "failure_kinds", {}).values())
            run["status"] = ("paused_quota" if quota else "paused_provider") if mode == "studio" else "cancelled"
            run["failure"] = ("request_budget_exhausted" if isinstance(error, GeminiProviderBudgetExceededError)
                              else "quota_exhausted" if quota else "provider_unavailable")
            room["state"] = run["status"] if mode == "studio" else room["state"]
        except GeminiProviderFatalError as error:
            run["status"] = "failed_provider"
            run["failure"] = error.failure_kind
            room["state"] = "drafting" if mode == "studio" else room["state"]
        finally:
            run["provider_attempts"].extend(self.provider.ledger[ledger_start:])
            await self.store.checkpoint(room)
        return run

    async def _execute(self, room, run, specification, source):
        """Menyimpan hasil tahap lengkap sebelum beralih ke tahap berikutnya."""
        context = self.sources.context(source)
        if run["plan"] is None:
            print(f'[studio] run={run["id"]} stage=plan', flush=True)
            for attempt in range(3):
                plan = await self.provider.invoke("studio_plan", prompts.PLAN, {
                    "specification": specification.model_dump(), "source": context,
                    "user_feedback": run.get("user_feedback"),
                    "previous_rejected_plan": None if not run.get("rejected_plan") else [
                        {"section_id": section["section_id"], "visual_ids": section["visual_ids"],
                         "evidence_ids": [item["evidence_id"] for item in section["evidence"]]}
                        for section in run["rejected_plan"]["sections"]],
                    "correction_needed": run.get("plan_error"),
                }, StudioPlan, "format-studio-plan@1.0")
                try:
                    validate_plan(plan, specification, source)
                except ValueError as error:
                    run.update(rejected_plan=plan.model_dump(), plan_error=str(error))
                    await self.store.checkpoint(room)
                    if attempt == 2:
                        run.update(status="failed_quality", failure="plan_evidence_invalid")
                        room["state"] = "drafting"
                        return
                else:
                    run["plan"] = plan.model_dump()
                    await self.store.checkpoint(room)
                    break
        if run["plan"]["clarification_question"]:
            run["status"] = "needs_clarification"
            room["state"] = "drafting"
            return
        while True:
            bind_point_addresses(run["outputs"])
            batches = build_section_batches(list(run["pending"]), specification)
            for batch_ids in batches:
                await write_section_batch(self, room, run, specification, source, batch_ids)
            bind_point_addresses(run["outputs"])
            if run["review"] is None:
                print(f'[studio] run={run["id"]} stage=evaluate cycle={run["repair_cycle"]}', flush=True)
                review = await review_report(self, room, run, specification, source)
                run["review"] = review.model_dump()
                await self.store.checkpoint(room)
            findings = report_findings(specification, run["outputs"], source) + run["review"]["findings"]
            run["quality_findings"] = findings
            if not findings:
                document = render_report(specification, source, run["outputs"], run["review"])
                run["document"] = build_document(specification, source, run["outputs"],
                    format_key=room["id"], revision=run["spec_version"]).model_dump(mode="json")
                await self.store.save_preview(run, document)
                run.update(status="ready")
                room["state"] = "preview_ready" if run["mode"] == "studio" else room["state"]
                return
            if run["repair_cycle"] >= 2:
                run.update(status="failed_quality", failure="quality_requirements_unmet")
                room["state"] = "drafting" if run["mode"] == "studio" else room["state"]
                return
            targets = {finding["section_id"] for finding in findings}
            for rule in specification.sections:
                if set(rule.depends_on) & targets:
                    targets.add(rule.id)
            run["pending"] = [rule.id for rule in specification.sections if rule.id in targets]
            if not run["pending"]:
                raise ValueError("Evaluator returned unknown section IDs")
            run.update(repair_cycle=run["repair_cycle"] + 1, review=None, repair_findings=findings)
            await self.store.checkpoint(room)
