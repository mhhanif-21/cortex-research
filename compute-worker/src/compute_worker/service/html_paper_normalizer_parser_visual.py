"""Mixin parser visual, tabel, dan formula untuk HTML paper."""

from __future__ import annotations

from collections.abc import Mapping

from compute_worker.service.html_paper_normalizer_models import (
    AssetReference,
    FormulaRecord,
    HtmlNormalizationError,
    VisualKind,
    VisualRecord,
    _normalize_space,
)


class _PaperHtmlParserVisualMixin:
    """Menangani container figure/table, baris tabel, dan capture formula."""

    def _start_visual(self, tag: str, attrs: Mapping[str, str]) -> None:
        class_names = set(attrs.get("class", "").split())
        kind: VisualKind = "table" if tag == "table" or "ltx_table" in class_names else "figure"
        visual_id = attrs.get("id") or f"{kind}-{len(self._visual_records) + 1}"
        self._visual = {
            "root_tag": tag,
            "kind": kind,
            "visual_id": visual_id,
            "source_section_id": self._current_section_id or "unsectioned",
            "source_position": self._position(),
            "caption_parts": [],
            "caption_depth": 0,
            "assets": [],
            "has_inline_svg": False,
            "nested_figure_depth": 0,
            "rows": [],
            "row": None,
            "cell": None,
            "pending_rowspans": {},
        }

    @staticmethod
    def _positive_span(value: str | None) -> int:
        try:
            return max(1, int(value or "1"))
        except ValueError:
            return 1

    def _finish_table_row(self) -> None:
        if self._visual is None or self._visual["row"] is None:
            return
        row = self._visual["row"]
        if not isinstance(row, list):
            raise HtmlNormalizationError("visual table row is invalid")
        if self._visual["cell"] is not None:
            row.append(self._visual["cell"])
            self._visual["cell"] = None

        occupied: dict[int, str] = {}
        pending = self._visual["pending_rowspans"]
        if not isinstance(pending, dict):
            raise HtmlNormalizationError("visual rowspan accumulator is invalid")
        for column, span in list(pending.items()):
            remaining, value = span
            occupied[column] = value
            if remaining <= 1:
                del pending[column]
            else:
                pending[column] = (remaining - 1, value)

        cursor = 0
        for cell in row:
            if not isinstance(cell, dict):
                raise HtmlNormalizationError("visual table cell is invalid")
            while cursor in occupied:
                cursor += 1
            value = _normalize_space("".join(cell["parts"]))
            for offset in range(cell["colspan"]):
                column = cursor + offset
                occupied[column] = value
                if cell["rowspan"] > 1:
                    pending[column] = (cell["rowspan"] - 1, value)
            cursor += cell["colspan"]
        if occupied:
            rows = self._visual["rows"]
            if not isinstance(rows, list):
                raise HtmlNormalizationError("visual table row accumulator is invalid")
            rows.append(tuple(occupied.get(index, "") for index in range(max(occupied) + 1)))
        self._visual["row"] = None

    def _finish_visual(self) -> None:
        if self._visual is None:
            raise HtmlNormalizationError("visual state is missing")
        self._finish_table_row()
        visual = self._visual
        caption = _normalize_space("".join(visual["caption_parts"]))
        assets = tuple(visual["assets"])
        if not caption and assets:
            caption = next(
                (
                    asset.source_path
                    for asset in assets
                    if isinstance(asset, AssetReference) and asset.source_path
                ),
                "(tanpa caption)",
            )
        record = VisualRecord(
            visual_id=str(visual["visual_id"]),
            kind=visual["kind"],
            source_section_id=str(visual["source_section_id"]),
            source_order=len(self._visual_records) + 1,
            caption=caption or "(tanpa caption)",
            assets=assets,
            table_rows=tuple(visual["rows"]),
            has_inline_svg=bool(visual["has_inline_svg"]),
            source_position=visual["source_position"],
        )
        self._visual_records.append(record)
        section = self._sections_by_id.get(record.source_section_id)
        if section is not None:
            section.visual_count += 1
        self._visual = None

    def _start_math(self, attrs: Mapping[str, str], target: list[str]) -> None:
        self._math_capture = {
            "depth": 1,
            "raw": [],
            "tex": [],
            "annotation_depth": None,
            "alttext": attrs.get("alttext") or attrs.get("aria-label"),
            "target": target,
            "source_position": self._position(),
            "source_section_id": self._current_section_id or "unsectioned",
        }

    def _continue_math(self, tag: str, attrs: Mapping[str, str]) -> None:
        if self._math_capture is None:
            raise HtmlNormalizationError("math capture state is missing")
        self._math_capture["depth"] = int(self._math_capture["depth"]) + 1
        if tag == "annotation" and attrs.get("encoding", "").lower() in {
            "application/x-tex",
            "application/x-latex",
        }:
            self._math_capture["annotation_depth"] = self._math_capture["depth"]

    def _finish_math(self, tag: str) -> bool:
        if self._math_capture is None:
            raise HtmlNormalizationError("math capture state is missing")
        capture = self._math_capture
        if tag == "annotation" and capture["annotation_depth"] == capture["depth"]:
            capture["annotation_depth"] = None
        capture["depth"] = int(capture["depth"]) - 1
        if tag != "math" or capture["depth"] != 0:
            return False

        formula = (
            str(capture["alttext"] or "")
            or _normalize_space("".join(capture["tex"]))
            or _normalize_space("".join(capture["raw"]))
        )
        if formula:
            target = capture["target"]
            if not isinstance(target, list):
                raise HtmlNormalizationError("math formula accumulator is invalid")
            target.append(f"\\({formula}\\)")
            self._formulas.append(
                FormulaRecord(
                    formula_id=f"formula-{len(self._formulas) + 1}",
                    latex=formula,
                    source_section_id=str(capture["source_section_id"]),
                    source_order=len(self._formulas) + 1,
                    source_position=capture["source_position"],
                )
            )
        self._math_capture = None
        return True
