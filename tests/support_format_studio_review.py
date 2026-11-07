"""Respons batas evaluator positif untuk tes kontrol alur, bukan bukti kualitas model nyata."""

import json


def semantic_review_response(request: dict) -> dict:
    """Menyediakan field protokol lengkap agar tes dapat mengganti satu verdict untuk kasus negatif."""
    data = json.loads(request["prompt_text"])
    evidence_id = data["source"]["evidence_catalog"][0]["evidence_id"]
    return {"section_id": data["section_rule"]["id"],
            "paragraph_checks": [{"point_id": point["point_id"], "supported": True, "distinct": True, "repeats_point_ids": [],
                                  "evidence_ids": [evidence_id], "issue": ""} for point in data["paragraphs"]],
            "topic_checks": [{"topic": topic, "covered": True, "issue": ""}
                             for topic in data["section_rule"]["required_topics"]],
            "coverage_checks": [{"point_id": point["point_id"], "covered": True, "source_supported": True,
                                 "response_point_ids": [data["paragraphs"][0]["point_id"]], "issue": ""}
                                for point in data["required_problems"]],
            "findings": [], "assessment": "Complete external-boundary fixture; not a live quality measurement"}
