"""Identitas JSON dan binding persetujuan contoh Studio yang bebas dependensi penyimpanan."""

import hashlib
import json


def canonical_hash(value: object) -> str:
    """Menghitung hash stabil terlepas dari urutan key JSONB PostgreSQL."""
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def preview_hash(room: dict) -> str:
    """Mengikat persetujuan ke hasil contoh terbaru dan isi dokumen yang benar-benar dibaca."""
    identifiers = room.get("preview_run_ids") or [key for key, run in room["runs"].items()
                                                 if run["spec_version"] == room["spec_version"]]
    return canonical_hash([{key: room["runs"][identifier].get(key) for key in
                            ("id", "identity", "spec_version", "status", "document")}
                           for identifier in sorted(identifiers)])


def stamp_new_messages(room: dict, known_count: int) -> None:
    """Memberi waktu hanya pada pesan baru tanpa mengarang timestamp riwayat lama."""
    from datetime import datetime, timezone
    from uuid import uuid5, NAMESPACE_URL

    for index in range(known_count, len(room["messages"])):
        message = room["messages"][index]
        message.setdefault("id", str(uuid5(NAMESPACE_URL, f"studio:{room['id']}:message:{index}")))
        message.setdefault("created_at", datetime.now(timezone.utc).isoformat())
