"""Verifikasi scope, versi immutable dan lock penyimpanan Studio lokal."""

from uuid import uuid4
import pytest
from compute_worker.service.format_studio.storage import StudioStore, StudioBusyError


def test_room_survives_restart_and_rejects_foreign_owner(tmp_path):
    """Memastikan data dipulihkan dari disk dan tidak terbaca melalui scope lain."""
    owner = str(uuid4())
    store = StudioStore(tmp_path)
    room = store.create(owner)
    room["messages"].append({"role": "user", "text": "Use more details"})
    store.save(room)
    restored = StudioStore(tmp_path).load(owner, room["id"])
    assert restored["messages"] == room["messages"]
    assert restored["version"] == 2
    with pytest.raises(FileNotFoundError):
        store.load(str(uuid4()), room["id"])


def test_exclusive_room_rejects_duplicate_generation(tmp_path):
    """Menolak penulis kedua selama request pertama memegang lock room."""
    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))
    with store.exclusive(room["owner_id"], room["id"]):
        with pytest.raises(StudioBusyError):
            with store.exclusive(room["owner_id"], room["id"]):
                pass


def test_path_traversal_is_not_an_identifier(tmp_path):
    """Menolak identifier yang mencoba keluar dari folder lokal proyek."""
    with pytest.raises(ValueError):
        StudioStore(tmp_path).load("../other", "../../etc")
