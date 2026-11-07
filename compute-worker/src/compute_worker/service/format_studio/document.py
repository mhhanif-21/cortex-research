"""Materialisasi isi Studio ke skema laporan bersama yang aman dan dinamis."""

from contracts.report_document import (
    ReportDocument, DocumentSection, ParagraphBlock, TableBlock, FigureBlock,
)


def build_document(specification, source: dict, outputs: list[dict], *, format_key: str, revision: int) -> ReportDocument:
    """Mengikat blok tampilan ke bukti dan aset sumber yang dipilih rencana."""
    visuals = {visual["id"]: visual for visual in source["visuals"]}
    sections = []
    for rule, output in zip(specification.sections, outputs, strict=True):
        blocks = [ParagraphBlock(text=point["text"], point_id=point["id"],
                                 addresses=point["addresses"], evidence=point["evidence"])
                  for point in output["points"]]
        for identifier in output["visual_ids"]:
            visual = visuals[identifier]
            if visual["kind"] == "table":
                blocks.append(TableBlock(source_visual_id=identifier, caption=visual["caption"], rows=visual["table_rows"]))
            else:
                blocks.append(FigureBlock(source_visual_id=identifier, caption=visual["caption"], asset_path=visual["asset_path"]))
        if output["visual_explanation"]:
            blocks.append(ParagraphBlock(text=output["visual_explanation"]))
        sections.append(DocumentSection(id=rule.id, title=rule.title, blocks=blocks))
    return ReportDocument(title=source["title"], format_key=format_key, format_revision=revision,
                          language=specification.language, source_identifier=source["id"],
                          source_hash=source["source_hash"], sections=sections)
