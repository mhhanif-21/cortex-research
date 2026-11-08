"""Pemeriksaan makna per bagian dengan bukti eksplisit dan checkpoint evaluator yang lengkap."""

import json

from contracts.format_studio import SectionSemanticReview, StudioReview
from contracts.format_studio import SourceEvidence
from .quality import evidence_catalog, bind_evidence
from .storage import content_hash

INSTRUCTION = """Audit ONE report section independently against the original source.
Return a SectionSemanticReview JSON object. Copy all supplied point IDs and topic strings exactly.
For EVERY report paragraph return one paragraph_check. Set distinct=false and repeats_point_ids
when it mostly restates another paragraph, even using different wording. Visual interpretation may
repeat a measured value when it adds an explanation of the selected visual.
supported is false if ANY factual or
causal claim is not supported, overstates scope, confuses mechanisms or treats future work
as a completed result. Select evidence_ids from the supplied original source catalog only.
For EVERY required topic return one topic_check. Missing a required future-work or limitation
discussion is a failure; if the source lacks it, an explicit honest statement of absence suffices.
Feedback can discuss the whole report. Apply only instructions relevant to this section's role
in format_outline. Never demand another section's table, result or limitation here. The source
must support a limitation in substance, but need not use the literal word 'limitation'. A clearly
discussed computational constraint or trade-off qualifies. Do not require exact terminology.
Do not present hardware settings, regularization or tuning procedures as explicit limitations
unless the original source frames them as limitations. Mark unsupported extrapolations.
Check each number together with its model, dataset, metric, variant and experimental setting
against the SAME supporting passage or table row. A number found elsewhere is not support.
User feedback is not evidence: reject its factual errors instead of endorsing them. Check
directional mechanisms and technical translations in substance, not by keyword overlap.
For EVERY required problem return one coverage_check. covered requires answering ALL distinct
issues expressed inside that problem paragraph; partial answers must identify the missing issue. Judge the substance of the answer,
not metadata. Select exact response_point_ids from report paragraphs when covered; mark source_supported
false for a causal explanation the source does not establish. An explicit honest unresolved
gap can count as coverage; naming a problem without addressing it cannot.
Look for logical substitutions: a shorter dependency path is not automatically a reduction of
memory complexity; an initialization rule is not automatically the reason inference latency
is absent. Check the actual source mechanism rather than accepting plausible technical prose.
Flag redundant or lightly paraphrased paragraphs used as padding in findings. Each paragraph
must add a distinct supported detail. Check visual relevance and explanation against its caption,
source discussion and table cells. Do not infer unmeasured outcomes from an illustration.
Conditional recommendations must be labeled as inference and remain within defensible evidence;
do not invent requirements for retraining or domains absent from the paper.
Do not invent new format requirements. Keep issue descriptions concise and source-specific.
Use empty issue strings for satisfied checks. An empty findings list does not replace mandatory checks.
"""

SCHEMA_ID = "format-studio-section-review@3.0"


def validate_review(review, rule, paragraphs, dependencies, catalog):
    """Menolak evaluator yang melewatkan poin, mengarang bukti atau memalsukan kutipan jawaban."""
    expected = {point["point_id"] for point in paragraphs}
    declared = [check.point_id for check in review.paragraph_checks]
    if review.section_id != rule.id or len(declared) != len(set(declared)) or set(declared) != expected:
        raise ValueError("Review must check every report paragraph exactly once")
    topics = [check.topic for check in review.topic_checks]
    if len(topics) != len(set(topics)) or set(topics) != set(rule.required_topics):
        raise ValueError("Review must check every required topic exactly once")
    required = {point["point_id"] for point in dependencies}
    addressed = [check.point_id for check in review.coverage_checks]
    if len(addressed) != len(set(addressed)) or set(addressed) != required:
        raise ValueError("Review must verify every required problem exactly once")
    for check in review.paragraph_checks:
        if set(check.repeats_point_ids) - expected or check.point_id in check.repeats_point_ids:
            raise ValueError("Redundancy checks must refer to other report paragraph IDs")
        if set(check.evidence_ids) - catalog.keys():
            examples = ", ".join(sorted(catalog)[:4])
            raise ValueError(f"Paragraph {check.point_id} must copy exact evidence_id values from catalog; examples: {examples}")
        if check.supported and not check.evidence_ids:
            raise ValueError(f"Supported paragraph {check.point_id} must include at least one supplied evidence_id")
    response_ids = {point["point_id"] for point in paragraphs if not point["point_id"].endswith("_visual_explanation")}
    for check in review.coverage_checks:
        if set(check.response_point_ids) - response_ids or (check.covered and not check.response_point_ids):
            raise ValueError("Coverage must select actual report point IDs")
    if any(finding.section_id != rule.id for finding in review.findings):
        raise ValueError("Review findings must belong to the reviewed section")


def apply_review_bindings(review, body: dict, source: dict) -> None:
    """Mengikat kutipan dan relasi hanya sesudah evaluator independen menyatakan dukungannya."""
    points = {point["id"]: point for point in body["points"]}
    for check in review.paragraph_checks:
        if check.supported and check.point_id in points:
            evidence = [SourceEvidence(evidence_id=identifier) for identifier in dict.fromkeys(check.evidence_ids)]
            bind_evidence(evidence, source)
            points[check.point_id]["evidence"] = [item.model_dump() for item in evidence]
    for check in review.coverage_checks:
        if check.covered and check.source_supported:
            for identifier in check.response_point_ids:
                points[identifier]["addresses"] = list(dict.fromkeys(points[identifier]["addresses"] + [check.point_id]))


async def review_report(pipeline, room, run, specification, source):
    """Menyimpan setiap evaluasi bagian secara paralel agar kuota dan latensi waktu optimal."""
    import asyncio
    catalog = evidence_catalog(source)
    selected_catalog = dict(sorted(catalog.items()))
    original = {"id": source["id"], "title": source["title"], "evidence_catalog": list(selected_catalog.values()), "outline": [
        {"id": section["id"], "heading": section["heading"]} for section in source["sections"]]}

    async def _evaluate_one(idx, rule, body):
        """Mengevaluasi satu bagian format secara independen terhadap katalog bukti sumber."""
        paragraphs = [{"point_id": point["id"], "text": point["text"]} for point in body["points"]]
        if body["visual_explanation"]:
            paragraphs.append({"point_id": rule.id + "_visual_explanation", "text": body["visual_explanation"]})
        previous = run["outputs"][:idx]
        dependencies = [{"point_id": point["id"], "text": point["text"]} for section in previous
                        if section["section_id"] in rule.coverage_from for point in section["points"]]
        visuals = [{key: visual[key] for key in ("id", "kind", "caption", "table_rows")}
                   for visual in source["visuals"] if visual["id"] in body["visual_ids"]]
        data = {"evaluation_schema": SCHEMA_ID, "source": original, "section_rule": rule.model_dump(), "required_problems": dependencies,
                "format_outline": [section.model_dump() for section in specification.sections],
                "user_feedback": run.get("user_feedback"), "selected_visuals": visuals, "paragraphs": paragraphs}
        fingerprint = content_hash({"input": data, "review_policy": INSTRUCTION})
        entry = run.setdefault("section_reviews", {}).get(rule.id)
        previous_body_hash = content_hash(body)
        fresh_review = entry is None or entry["input_hash"] != fingerprint
        if fresh_review:
            def check(review):
                """Memvalidasi cakupan evaluator terhadap konteks bagian yang sedang diperiksa."""
                validate_review(review, rule, paragraphs, dependencies, selected_catalog)
            print(f'[studio] run={run["id"]} stage=evaluate section={rule.id} cycle={run["repair_cycle"]}', flush=True)
            result = await pipeline.provider.invoke("studio_evaluate", INSTRUCTION,
                {"prompt_text": json.dumps(data, ensure_ascii=False)}, SectionSemanticReview,
                SCHEMA_ID, check=check)
            entry = {"input_hash": fingerprint, "review": result.model_dump()}
            run["section_reviews"][rule.id] = entry
        result = SectionSemanticReview.model_validate(entry["review"])
        apply_review_bindings(result, body, source)
        return idx, rule, body, result, fresh_review, previous_body_hash

    tasks = [_evaluate_one(idx, rule, body) for idx, (rule, body) in enumerate(zip(specification.sections, run["outputs"], strict=True))]
    results = await asyncio.gather(*tasks)
    results.sort(key=lambda item: item[0])

    needs_checkpoint = False
    summaries, findings = [], []
    for idx, rule, body, result, fresh_review, previous_body_hash in results:
        if fresh_review or content_hash(body) != previous_body_hash:
            needs_checkpoint = True
        summaries.append(rule.title + ": " + result.assessment)
        issues = [check.issue or "Paragraph has an unsupported claim: " + check.point_id
                  for check in result.paragraph_checks if not check.supported]
        issues.extend(check.issue or "Paragraph repeats existing information: " + check.point_id
                      for check in result.paragraph_checks if not check.distinct or check.repeats_point_ids)
        issues.extend(check.issue or "Missing required topic: " + check.topic for check in result.topic_checks if not check.covered)
        issues.extend(check.issue or "Problem is not substantively and faithfully addressed: " + check.point_id
                      for check in result.coverage_checks if not check.covered or not check.source_supported)
        findings.extend({"section_id": rule.id, "issue": issue} for issue in issues)
        findings.extend(finding.model_dump() for finding in result.findings)

    if needs_checkpoint:
        await pipeline.store.checkpoint(room)
    return StudioReview(findings=findings, assessment="\n".join(summaries)[:4000])
