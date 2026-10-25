"""Normalisasi payload mentah Gemini menjadi struktur plan dan section."""

from __future__ import annotations

from typing import Any, Mapping


def _normalize_structure_plan(decoded_dict: dict[str, Any], untrusted_input: Any) -> None:
    """Menormalisasi struktur rencana provider ke bentuk kontrak laporan kanonik."""
    decoded_dict.setdefault("heading_policy", "source_english_exact")
    if not isinstance(untrusted_input, Mapping):
        return

    norm_source = untrusted_input.get("normalized_source")
    source_sections: list[Mapping[str, Any]] = []
    if isinstance(norm_source, Mapping):
        outline = norm_source.get("reportable_outline")
        if isinstance(outline, list):
            source_sections = [s for s in outline if isinstance(s, Mapping)]

    cp = untrusted_input.get("content_plan")
    findings: list[Mapping[str, Any]] = []
    planned_visual_ids: set[str] = set()
    if isinstance(cp, Mapping):
        kf = cp.get("key_findings")
        if isinstance(kf, list):
            findings = [f for f in kf if isinstance(f, Mapping)]
        vp = cp.get("visual_plan")
        if isinstance(vp, list):
            planned_visual_ids = {
                str(v.get("visual_id"))
                for v in vp
                if isinstance(v, Mapping) and v.get("visual_id")
            }
    finding_ids = [str(f["finding_id"]) for f in findings if f.get("finding_id")]

    raw_sections = decoded_dict.get("report_sections")
    gemini_sec_map: dict[str, dict[str, Any]] = {}
    if isinstance(raw_sections, list):
        for s in raw_sections:
            if isinstance(s, dict) and s.get("source_section_id"):
                gemini_sec_map[str(s["source_section_id"])] = s

    if source_sections:
        normalized_sections: list[dict[str, Any]] = []
        placed_visual_ids: set[str] = set()
        for src in source_sections:
            sec_id = str(src.get("source_section_id") or "")
            sec_kind = str(src.get("section_kind") or "content_section")
            heading = str(src.get("heading") or "")
            heading_level = int(src.get("heading_level") or 2)
            gem = gemini_sec_map.get(sec_id, {})

            if sec_kind == "container_only":
                key_point_ids: list[str] = []
                visual_placements: list[dict[str, Any]] = []
            else:
                raw_pts = gem.get("key_point_ids")
                valid_pts = [
                    str(p)
                    for p in raw_pts
                    if str(p) in finding_ids
                ] if isinstance(raw_pts, list) else []
                if not valid_pts:
                    matched = [
                        str(f["finding_id"])
                        for f in findings
                        if sec_id in f.get("source_section_ids", [])
                    ]
                    valid_pts = matched or (finding_ids[:1] if finding_ids else ["finding-1"])
                key_point_ids = valid_pts

                raw_vp = gem.get("visual_placements")
                visual_placements = []
                if isinstance(raw_vp, list):
                    for vp_entry in raw_vp:
                        if isinstance(vp_entry, dict) and vp_entry.get("visual_id"):
                            vid = str(vp_entry["visual_id"])
                            if vid in planned_visual_ids and vid not in placed_visual_ids:
                                visual_placements.append({
                                    "visual_id": vid,
                                    "placement_intent": str(vp_entry.get("placement_intent") or "illustrate_findings"),
                                    "needs_interpretation": bool(vp_entry.get("needs_interpretation", False)),
                                })
                                placed_visual_ids.add(vid)

            normalized_sections.append({
                "source_section_id": sec_id,
                "heading": heading,
                "heading_level": heading_level,
                "section_kind": sec_kind,
                "purpose_id": gem.get("purpose_id") or "purpose-section",
                "key_point_ids": key_point_ids,
                "visual_placements": visual_placements,
            })
        decoded_dict["report_sections"] = normalized_sections


def _normalize_section_bodies(decoded_dict: dict[str, Any], untrusted_input: Any) -> None:
    """Menormalisasi isi bagian provider ke kontrak body laporan yang tervalidasi."""
    if not isinstance(untrusted_input, Mapping):
        return

    sp = untrusted_input.get("structure_plan")
    planned_sections: list[Mapping[str, Any]] = []
    if isinstance(sp, Mapping):
        rs = sp.get("report_sections")
        if isinstance(rs, list):
            planned_sections = [s for s in rs if isinstance(s, Mapping)]

    raw_bodies = decoded_dict.get("section_bodies")
    gemini_bodies_map: dict[str, dict[str, Any]] = {}
    if isinstance(raw_bodies, list):
        for b in raw_bodies:
            if isinstance(b, dict) and b.get("source_section_id"):
                gemini_bodies_map[str(b["source_section_id"])] = b

    if planned_sections:
        normalized_bodies: list[dict[str, Any]] = []
        for p_sec in planned_sections:
            sec_id = str(p_sec.get("source_section_id") or "")
            sec_kind = str(p_sec.get("section_kind") or "content_section")
            heading = str(p_sec.get("heading") or "")
            gem = gemini_bodies_map.get(sec_id, {})

            evidence_refs = gem.get("evidence_refs")
            if not isinstance(evidence_refs, list) or not evidence_refs:
                evidence_refs = [sec_id]
            else:
                evidence_refs = [str(r) for r in evidence_refs if str(r).strip()] or [sec_id]

            if sec_kind == "container_only":
                normalized_bodies.append({
                    "source_section_id": sec_id,
                    "prose_indonesian": "",
                    "visual_leads": [],
                    "evidence_refs": evidence_refs,
                })
            else:
                prose = str(gem.get("prose_indonesian") or "").strip()
                if not prose:
                    raise ValueError(f"Missing required prose_indonesian for content section '{sec_id}' ({heading})")

                expected_placements = p_sec.get("visual_placements", [])
                expected_vids = [
                    str(vp["visual_id"])
                    for vp in expected_placements
                    if isinstance(vp, Mapping) and vp.get("visual_id")
                ]
                raw_leads = gem.get("visual_leads", [])
                lead_map: dict[str, dict[str, Any]] = {}
                if isinstance(raw_leads, list):
                    for l in raw_leads:
                        if isinstance(l, dict) and l.get("visual_id"):
                            lead_map[str(l["visual_id"])] = l

                norm_leads: list[dict[str, Any]] = []
                for vid in expected_vids:
                    l_entry = lead_map.get(vid, {})
                    lead_text = str(l_entry.get("lead_indonesian") or "").strip()
                    if not lead_text:
                        raise ValueError(f"Missing required visual lead for visual '{vid}' in section '{sec_id}'")
                    raw_l_ev = l_entry.get("evidence_refs")
                    if isinstance(raw_l_ev, list) and raw_l_ev:
                        l_ev = [str(r) for r in raw_l_ev if str(r).strip()] or [vid]
                    else:
                        l_ev = [vid]
                    norm_leads.append({
                        "visual_id": vid,
                        "lead_indonesian": lead_text,
                        "evidence_refs": l_ev,
                    })

                normalized_bodies.append({
                    "source_section_id": sec_id,
                    "prose_indonesian": prose,
                    "visual_leads": norm_leads,
                    "evidence_refs": evidence_refs,
                })
        decoded_dict["section_bodies"] = normalized_bodies
