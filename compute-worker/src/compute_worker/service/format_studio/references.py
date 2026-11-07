"""Normalisasi referensi poin menjadi label pembaca tanpa mengubah metadata relasi."""

import re


def bind_point_addresses(outputs: list[dict]) -> None:
    """Mempertahankan hanya relasi ke poin sebelumnya tanpa mengarang relasi pengganti."""
    known = set()
    for section in outputs:
        for point in section["points"]:
            point["addresses"] = list(dict.fromkeys(value for value in point["addresses"] if value in known))
        known.update(point["id"] for point in section["points"])


def readable_references(text: str, previous: list[dict], specification, visuals=()) -> str:
    """Mengganti ID poin dan visual dengan label sumber tanpa mengubah metadata relasi."""
    titles = {section.id: section.title for section in specification.sections}
    ordinals = ("pertama", "kedua", "ketiga", "keempat", "kelima", "keenam", "ketujuh",
                "kedelapan", "kesembilan", "kesepuluh", "kesebelas", "kedua belas",
                "ketiga belas", "keempat belas", "kelima belas")
    labels = {}
    for section in previous:
        for index, point in enumerate(section["points"]):
            order = ordinals[index] if index < len(ordinals) else "berikutnya"
            labels[point["id"]] = f'poin {order} pada bagian {titles[section["section_id"]]}'
    for visual in visuals:
        caption = visual["caption"]
        match = re.match(r"(?:figure|fig\.?|table|gambar|tabel)\s+(\S+?)(?:\s*[:.]|\s|$)", caption, re.I)
        kind = "Gambar" if visual["kind"] == "figure" else "Tabel"
        if specification.language.casefold() not in {"indonesian", "bahasa indonesia", "id"}:
            kind = "Figure" if visual["kind"] == "figure" else "Table"
        labels[visual["id"]] = f"{kind} {match.group(1)}" if match else f"{kind} dari paper sumber"
    if not labels:
        return text
    pattern = r"(?<![A-Za-z0-9_])(?:" + "|".join(re.escape(key) for key in sorted(labels, key=len, reverse=True)) + r")(?![A-Za-z0-9_])"
    text = re.sub(pattern, lambda match: labels[match.group()], text)
    text = re.sub(r"\b(?:gambar|figure|fig\.?)\s+((?:Gambar|Figure)\b)", r"\1", text, flags=re.I)
    return re.sub(r"\b(?:tabel|table)\s+((?:Tabel|Table)\b)", r"\1", text, flags=re.I)
