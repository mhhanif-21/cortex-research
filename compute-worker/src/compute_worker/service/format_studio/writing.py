"""Penulisan adaptif bagian panjang dengan unit kecil dan checkpoint khusus Studio."""

import math
from contracts.format_studio import SectionOutput, StudioBatchWriteOutput
from . import prompts
from .quality import bind_evidence, evidence_findings, word_count, source_number_tokens
from .quality import numeric_tokens, canonicalize_numeric_prose
from .storage import content_hash
from .references import readable_references


def build_section_batches(section_ids: list[str], specification, max_batch_words: int = 1200) -> list[list[str]]:
    """Membagi bagian-bagian format ke dalam batch adaptif (1 sampai 3 bagian per batch)."""
    batches = []
    current_batch = []
    current_words = 0
    word_limits = specification.word_limits()
    for sec_id in section_ids:
        sec_rule = next(s for s in specification.sections if s.id == sec_id)
        max_w = word_limits.get(sec_id, sec_rule.max_words)
        if max_w > 500:
            if current_batch:
                batches.append(current_batch)
                current_batch = []
                current_words = 0
            batches.append([sec_id])
            continue
        if current_batch and (len(current_batch) >= 3 or (current_words + max_w > max_batch_words)):
            batches.append(current_batch)
            current_batch = []
            current_words = 0
        current_batch.append(sec_id)
        current_words += max_w
    if current_batch:
        batches.append(current_batch)
    return batches


async def write_section_batch(pipeline, room, run, specification, source, batch_ids: list[str]):
    """Menulis satu batch bagian secara adaptif untuk meminimalkan waktu dan latensi panggilan AI."""
    order = [s.id for s in specification.sections]
    word_limits = specification.word_limits()
    if len(batch_ids) == 1:
        sec_id = batch_ids[0]
        rule = next(s for s in specification.sections if s.id == sec_id)
        candidate = reviewed_distinct_section(run, sec_id)
        if candidate is not None:
            run["outputs"] = [b for b in run["outputs"] if b["section_id"] != sec_id] + [candidate]
            if sec_id in run["pending"]:
                run["pending"].remove(sec_id)
            run["outputs"].sort(key=lambda b: order.index(b["section_id"]))
            await pipeline.store.checkpoint(room)
            return
        if (rule.min_words + word_limits[sec_id]) // 2 > 750:
            return await write_section(pipeline, room, run, specification, source, sec_id)
    earliest_idx = min(order.index(sid) for sid in batch_ids)
    previous = [b for b in run["outputs"] if order.index(b["section_id"]) < earliest_idx]
    used_visual_ids = [vid for b in run["outputs"] for vid in b.get("visual_ids", [])]
    batch_rules = [next(s for s in specification.sections if s.id == sid).model_copy(update={"max_words": word_limits[sid]}) for sid in batch_ids]
    plans = [s for s in run["plan"]["sections"] if s["section_id"] in batch_ids]
    needed_section_ids = {item["source_section_id"] for p in plans for item in p.get("evidence", [])}
    needed_visual_ids = {vid for p in plans for vid in p.get("visual_ids", [])}
    allowed_numbers = sorted(source_number_tokens(source))
    data = {
        "source_identity": {"id": source["id"], "title": source["title"]},
        "format_instructions": specification.instructions, "language": specification.language,
        "user_feedback": run.get("user_feedback"), "allowed_numeric_tokens": allowed_numbers,
        "used_visual_ids": used_visual_ids,
        "batch_section_rules": [r.model_dump() for r in batch_rules],
        "plans": plans, "previous_sections": previous,
        "source_sections": [s for s in source["sections"] if s["id"] in needed_section_ids],
        "visuals": [v for v in source["visuals"] if v["id"] in needed_visual_ids],
        "repair_findings": [f for f in run.get("repair_findings", []) if f.get("section_id") in batch_ids],
    }
    output = await pipeline.provider.invoke(
        "studio_write", prompts.WRITE_BATCH, data,
        StudioBatchWriteOutput, "format-studio-batch-write@1.0",
    )
    for sec_out in output.sections:
        if sec_out.section_id not in batch_ids:
            continue
        for p_idx, point in enumerate(sec_out.points):
            bind_evidence(point.evidence, source)
            point.text = readable_references(point.text, previous, specification, source["visuals"])
            point.text = canonicalize_numeric_prose(point.text, allowed_numbers)
            point.id = f"{sec_out.section_id}_point{p_idx + 1}"
        sec_out.visual_explanation = readable_references(sec_out.visual_explanation, previous, specification, source["visuals"])
        sec_out.visual_explanation = canonicalize_numeric_prose(sec_out.visual_explanation, allowed_numbers)
        if any(evidence_findings(point.evidence, source) for point in sec_out.points):
            raise ValueError("Writer returned ungrounded evidence ID")
        run["outputs"] = [b for b in run["outputs"] if b["section_id"] != sec_out.section_id] + [sec_out.model_dump()]
        if sec_out.section_id in run["pending"]:
            run["pending"].remove(sec_out.section_id)
    run["outputs"].sort(key=lambda b: order.index(b["section_id"]))
    await pipeline.store.checkpoint(room)


async def write_section(pipeline, room, run, specification, source, identifier):
    """Membagi anggaran bagian panjang tanpa mengubah aturan format yang diminta."""
    rule = next(section for section in specification.sections if section.id == identifier)
    rule = rule.model_copy(update={"max_words": specification.word_limits()[identifier]})
    order = [section.id for section in specification.sections]
    previous = [body for body in run["outputs"] if order.index(body["section_id"]) < order.index(identifier)]
    plan = next(section for section in run["plan"]["sections"] if section["section_id"] == identifier)
    needed = rule.min_words
    for relation in specification.length_rules:
        other = next((body for body in previous if body["section_id"] == relation.shorter_section), None)
        if relation.longer_section == identifier and other:
            needed = max(needed, math.ceil(word_count(other) * relation.minimum_ratio))
    if needed > rule.max_words:
        raise ValueError("The requested length ratio cannot fit this section; revise its word range")
    target = (needed + rule.max_words) // 2
    count = min(6, math.ceil(target / 220)) if target > 400 else 1
    key = f'{identifier}:{run["repair_cycle"]}:{content_hash(prompts.WRITE)[:12]}'
    parts = run.setdefault("section_parts", {}).setdefault(key, [])
    dependency_ids = [point["id"] for body in previous if body["section_id"] in rule.coverage_from for point in body["points"]]
    if count == 1 and not parts:
        candidate = reviewed_distinct_section(run, identifier)
        if candidate is not None:
            if needed <= word_count(candidate) <= rule.max_words:
                parts.append(candidate)
            else:
                run.setdefault("rejected_units", {})[f"{key}:0"] = candidate
    while len(parts) < count:
        index = len(parts)
        part_rule = rule.model_copy(update={"min_words": math.ceil(needed / count), "max_words": rule.max_words // count})
        section_ids = {item["source_section_id"] for item in plan["evidence"]}
        current = next((body for body in run["outputs"] if body["section_id"] == identifier), None)
        selected_visuals = plan["visual_ids"] if index == 0 else []
        key_points = plan["key_points"][index::count] or plan["key_points"]
        print(f'[studio] run={run["id"]} stage=write section={identifier} part={index + 1}/{count} cycle={run["repair_cycle"]}', flush=True)
        data = {
            "source_identity": {"id": source["id"], "title": source["title"]},
            "format_instructions": specification.instructions, "language": specification.language,
            "user_feedback": run.get("user_feedback"),
            "allowed_numeric_tokens": sorted(source_number_tokens(source)),
            "section_rule": part_rule.model_dump(), "minimum_required_words": part_rule.min_words,
            "target_word_count": (part_rule.min_words + part_rule.max_words) // 2,
            "part_index": index + 1, "part_count": count,
            "key_points_for_this_part": key_points,
            "plan": dict(plan, key_points=key_points, visual_ids=selected_visuals), "previous_sections": previous,
            "previous_parts": parts, "current_section_to_repair": current if count == 1 else None,
            "evidence_catalog": plan["evidence"],
            "required_response_point_ids": dependency_ids[index::count],
            "source_sections": [section for section in source["sections"] if section["id"] in section_ids],
            "visuals": [visual for visual in source["visuals"] if visual["id"] in selected_visuals],
            "repair_findings": [item for item in run["repair_findings"] if item["section_id"] == identifier],
        }
        output = await write_unit(pipeline, room, run, data, key, index, part_rule)
        known = {item["id"] for body in previous for item in body["points"]}
        for point_index, point in enumerate(output.points):
            bind_evidence(point.evidence, source)
            point.text = readable_references(point.text, previous, specification, source["visuals"])
            point.id = f"{identifier}_part{index + 1}_point{point_index + 1}"
            discarded = set(point.addresses) - known
            if discarded:
                run.setdefault("metadata_warnings", []).append({"section_id": identifier, "discarded_addresses": sorted(discarded)})
            point.addresses = list(dict.fromkeys(value for value in point.addresses if value in known))
        output.visual_explanation = readable_references(output.visual_explanation, previous, specification, source["visuals"])
        if output.section_id != identifier or any(evidence_findings(point.evidence, source) for point in output.points):
            raise ValueError("Writer returned an invalid section or ungrounded evidence ID")
        parts.append(output.model_dump())
        await pipeline.store.checkpoint(room)
    combined = SectionOutput(
        section_id=identifier, points=[point for part in parts for point in part["points"]],
        visual_ids=list(plan["visual_ids"]),
        visual_explanation=" ".join(part["visual_explanation"] for part in parts if part["visual_explanation"]),
    )
    run["outputs"] = [body for body in run["outputs"] if body["section_id"] != identifier] + [combined.model_dump()]
    run["outputs"].sort(key=lambda body: order.index(body["section_id"]))
    run["pending"].remove(identifier)
    await pipeline.store.checkpoint(room)


async def write_unit(pipeline, room, run, data, key, index, rule):
    """Memperbaiki unit terlalu pendek sebelum disimpan sebagai checkpoint lengkap."""
    attempt_key = f"{key}:{index}"
    rejected = run.setdefault("rejected_units", {}).get(attempt_key)
    for _ in range(5):
        unit_findings = run.setdefault("rejected_unit_findings", {}).get(attempt_key, [])
        minimum, maximum = rule.min_words, rule.max_words
        target = (minimum + maximum) // 2
        visual_words = min(30, target // 4) if data["plan"]["visual_ids"] else 0
        point_count = max(1, min(len(data["key_points_for_this_part"]), (target - visual_words) // 35 or 1))
        words_per_point = (target - visual_words) // point_count
        budget_instruction = (
            f"For THIS writing unit, write exactly {point_count} content points of about {words_per_point} words each. "
            "Each point must be a developed paragraph of several complete sentences, not a one-sentence bullet. "
            f"Group related key topics inside these points. Reserve about {visual_words} words for visual_explanation. "
            f"Your output MUST contain {minimum}–{maximum} NEW words in point text plus visual_explanation; "
            "IDs, evidence quotes and captions do not count."
        )
        if rejected:
            measured = word_count(rejected)
            budget_instruction += f" The rejected unit had {measured} words; make the rewritten unit {'shorter' if measured > rule.max_words else 'longer'}."
        request = dict(data, previous_rejected_unit=rejected, output_corrections=unit_findings,
                       length_correction=None if rejected is None else {
                           "actual_words": word_count(rejected), "minimum_words": rule.min_words,
                           "maximum_words": rule.max_words,
                           "instruction": "Rewrite this unit with substantive mechanism and evidence detail. The word count is measured by the backend; do not return another short outline.",
                       })
        budget_instruction += (
            " Assign distinct source key points to paragraphs in order. Cover every assigned key point once. "
            "Rewrite the COMPLETE unit; never append to a previous rejected unit or use it as a template. "
            "Expand each fact with supported explanation to meet the target without repeating another fact."
        )
        revision = paragraph_revision(data, rejected, unit_findings, rule)
        if revision is not None:
            paragraph_index, request = revision
            budget_instruction = (
                "Return exactly ONE complete replacement paragraph for paragraph_to_expand. "
                f"Write {request['minimum_required_words']}–{request['section_rule']['max_words']} words, "
                "developing this same fact with original source evidence and a substantive qualification. "
                "Do not repeat other_paragraphs. Do not summarize the whole section. "
                "The backend replaces this paragraph and preserves all others; never append new points. "
                "Return empty visual_ids and visual_explanation."
            )
        output = await pipeline.provider.invoke("studio_write", prompts.WRITE + "\n" + budget_instruction, request,
                                                SectionOutput, "format-studio-section@1.0")
        if revision is not None:
            if len(output.points) != 1:
                run["rejected_unit_findings"][attempt_key] = ["Return exactly one replacement paragraph"]
                continue
            expanded = SectionOutput.model_validate(rejected)
            expanded.points[paragraph_index] = output.points[0]
            output = expanded
        seen = {" ".join(point["text"].casefold().split()) for part in data["previous_parts"] for point in part["points"]}
        unique = []
        for point in output.points:
            text = " ".join(point.text.casefold().split())
            if text not in seen:
                unique.append(point)
                seen.add(text)
        output = output.model_copy(update={"points": unique})
        for point in output.points:
            point.text = canonicalize_numeric_prose(point.text, data["allowed_numeric_tokens"])
        output.visual_explanation = canonicalize_numeric_prose(output.visual_explanation, data["allowed_numeric_tokens"])
        count = word_count(output.model_dump())
        prose = " ".join(point.text for point in output.points) + " " + output.visual_explanation
        numbers = numeric_tokens(prose) - set(data["allowed_numeric_tokens"])
        findings = ["Copy exact numeric tokens from source; unsupported: " + ", ".join(sorted(numbers))] if numbers else []
        run["rejected_unit_findings"][attempt_key] = findings
        if output.points and not findings and rule.min_words <= count <= rule.max_words:
            run["rejected_units"].pop(attempt_key, None)
            run["rejected_unit_findings"].pop(attempt_key, None)
            return output
        rejected = output.model_dump()
        run["rejected_units"][attempt_key] = rejected
        await pipeline.store.checkpoint(room)
    issue = "; ".join(findings) if findings else f"Writing unit remains outside {rule.min_words}–{rule.max_words} words after bounded repair"
    raise WritingQualityError(rule.id, issue)


def paragraph_revision(data, rejected, findings, rule):
    """Mengembangkan paragraf terpendek ketika isi sah masih kurang panjang, tanpa menambah pengulangan."""
    if not rejected or findings or not rejected["points"] or word_count(rejected) >= rule.min_words:
        return None
    index = min(range(len(rejected["points"])), key=lambda value: len(rejected["points"][value]["text"].split()))
    point = rejected["points"][index]
    current = len(point["text"].split())
    remaining = rule.max_words - (word_count(rejected) - current)
    minimum = min(remaining, current + rule.min_words - word_count(rejected) + 8)
    maximum = min(remaining, minimum + 30)
    return index, dict(data, paragraph_to_expand=point,
        other_paragraphs=[value["text"] for position, value in enumerate(rejected["points"]) if position != index],
        section_rule=dict(data["section_rule"], min_words=minimum, max_words=maximum),
        minimum_required_words=minimum, target_word_count=(minimum + maximum) // 2,
        key_points_for_this_part=[point["text"]], plan=dict(data["plan"], key_points=[point["text"]], visual_ids=[]),
        current_section_to_repair=None, previous_example_draft=[],
        required_response_point_ids=point["addresses"],
        visuals=[], previous_rejected_unit=None, length_correction=None)


def reviewed_distinct_section(run, identifier):
    """Membuang hanya duplikat terverifikasi; hasil tetap melewati pemeriksaan panjang dan evaluasi ulang."""
    body = next((item for item in run["outputs"] if item["section_id"] == identifier), None)
    review = run.get("section_reviews", {}).get(identifier, {}).get("review")
    if body is None or review is None:
        return None
    if (any(not item["supported"] for item in review["paragraph_checks"])
            or any(not item["covered"] for item in review["topic_checks"])
            or any(not item["covered"] or not item["source_supported"] for item in review["coverage_checks"])):
        return None
    checks = {item["point_id"]: item for item in review["paragraph_checks"]}
    kept, identifiers = [], set()
    for point in body["points"]:
        check = checks.get(point["id"])
        if check and identifiers.intersection(check["repeats_point_ids"]):
            continue
        kept.append(point)
        identifiers.add(point["id"])
    return dict(body, points=kept) if kept and len(kept) < len(body["points"]) else None


class WritingQualityError(ValueError):
    """Unit gagal memenuhi aturan format setelah perbaikan lokal yang dibatasi."""

    def __init__(self, section_id: str, issue: str):
        """Menyediakan temuan aman untuk dilaporkan pada hasil Studio."""
        super().__init__(issue)
        self.section_id = section_id
