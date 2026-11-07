"""Regresi PostgreSQL nyata untuk checkpoint Studio, lease dan revisi immutable."""

from copy import deepcopy
from datetime import datetime, timezone
from uuid import UUID, uuid4

import asyncpg
import pytest

from tests.e2e.seed import seed_scope
from persistence.format_studio import StudioRepository, StudioNotFoundError, StudioConflictError, digest
from compute_worker.repository.job_repository import WorkerJobRepository
from compute_worker.service.format_studio.durable_storage import AsyncpgStudioStore
from support_format_studio import SPEC, FixtureProvider


async def prepare(pool):
    """Menyediakan scope dan command nyata yang telah diklaim worker."""
    tenant, user = uuid4(), uuid4()
    await seed_scope(pool, tenant, user)
    repository = StudioRepository(pool, tenant, user)
    room = await repository.create(uuid4())
    await repository.enqueue(UUID(room["id"]), "chat", {"text": "Buat format"}, request_id=uuid4(),
                             expected_version=room["version"], correlation_id=uuid4())
    job = await WorkerJobRepository(pool).claim_next("studio-test", datetime.now(timezone.utc))
    provider = FixtureProvider()
    provider.cooldowns, provider.failures = {}, {}
    return repository, room, job, provider


@pytest.mark.asyncio
async def test_checkpoint_survives_new_store_and_rejects_stale_writer(db_pool):
    """Checkpoint terikat versi, bukan memori proses, dan stale writer tidak menimpa hasil."""
    repository, room, job, provider = await prepare(db_pool)
    stale = deepcopy(room)
    store = AsyncpgStudioStore(repository, room, job, "studio-test", provider)
    room.update(specification=deepcopy(SPEC), spec_version=1)
    await store.checkpoint(room)
    restored = await repository.room(UUID(room["id"]))
    assert restored["specification"] == SPEC and restored["version"] == room["version"]
    with pytest.raises(StudioConflictError, match="replaced"):
        await AsyncpgStudioStore(repository, stale, job, "studio-test", provider).checkpoint(stale)
    foreign = StudioRepository(db_pool, uuid4(), uuid4())
    with pytest.raises(StudioNotFoundError):
        await foreign.room(UUID(room["id"]))


@pytest.mark.asyncio
async def test_expired_or_reassigned_job_lease_cannot_checkpoint(db_pool):
    """Respons provider lama tidak dapat dipublikasikan sesudah pergantian pemilik lease."""
    repository, room, job, provider = await prepare(db_pool)
    await db_pool.execute("UPDATE job_queue SET lease_owner='new-worker' WHERE job_id=$1", job.id)
    with pytest.raises(StudioConflictError, match="lease"):
        await AsyncpgStudioStore(repository, room, job, "studio-test", provider).checkpoint(room)
    await db_pool.execute("UPDATE job_queue SET lease_owner='studio-test',attempt_count=attempt_count+1 WHERE job_id=$1", job.id)
    with pytest.raises(StudioConflictError, match="lease"):
        await AsyncpgStudioStore(repository, room, job, "studio-test", provider).checkpoint(room)
    assert (await repository.room(UUID(room["id"])))["version"] == 1


@pytest.mark.asyncio
async def test_command_replay_conflict_and_published_revision_are_immutable(db_pool):
    """Replay tidak menduplikasi job, payload berbeda ditolak dan revisi tidak dapat diedit."""
    repository, room, job, provider = await prepare(db_pool)
    command = await repository.command(job.id)
    replay = await repository.enqueue(UUID(room["id"]), "chat", {"text": "Buat format"},
        request_id=command["idempotency_key"], expected_version=999, correlation_id=uuid4())
    assert replay["id"] == job.id
    with pytest.raises(StudioConflictError, match="different command"):
        await repository.enqueue(UUID(room["id"]), "chat", {"text": "Pesan berbeda"},
            request_id=command["idempotency_key"], expected_version=1, correlation_id=uuid4())
    room.update(specification=deepcopy(SPEC), spec_version=1,
                runs={"preview": {"status": "ready", "spec_version": 1}})
    room["summary"] = {"spec_hash": digest(SPEC), "summary_hash": digest("final summary"), "spec_version": 1}
    saved = await repository.publish(room, specification_hash=digest(SPEC), summary_hash=digest("final summary"))
    assert saved["revision"] == 1
    with pytest.raises(asyncpg.RaiseError, match="immutable"):
        await db_pool.execute("UPDATE report_format_revisions SET specification='{}'::jsonb WHERE format_id=$1", UUID(room["id"]))
    await repository.archive(UUID(room["id"]))
    assert await repository.formats() == []
    assert (await repository.revision(UUID(room["id"]), 1, include_archived=True))["specification"] == SPEC


@pytest.mark.asyncio
async def test_unrelated_checkpoint_does_not_restore_archived_format(db_pool):
    """Hanya konfirmasi publikasi baru boleh mengaktifkan ulang format dari arsip."""
    repository, room, job, provider = await prepare(db_pool)
    room.update(specification=deepcopy(SPEC), spec_version=1, state="published",
                runs={"preview": {"status": "ready", "spec_version": 1}},
                published={"format_id": room["id"], "revision": 1, "confirmation_id": str(uuid4())})
    room["summary"] = {"spec_hash": digest(SPEC), "summary_hash": digest("approved"), "spec_version": 1}
    store = AsyncpgStudioStore(repository, room, job, "studio-test", provider)
    await store.checkpoint(room)
    await repository.archive(UUID(room["id"]))
    restored = await repository.room(UUID(room["id"]))
    await AsyncpgStudioStore(repository, restored, job, "studio-test", provider).checkpoint(restored)
    assert await repository.formats() == []


@pytest.mark.asyncio
async def test_reconfirming_unchanged_format_keeps_original_revision_approval(db_pool):
    """Preview baru dapat mengonfirmasi definisi sama tanpa mengubah persetujuan snapshot immutable."""
    repository, room, job, provider = await prepare(db_pool)
    room.update(specification=deepcopy(SPEC), spec_version=1,
                runs={"preview": {"status": "ready", "spec_version": 1}})
    room["summary"] = {"spec_hash": digest(SPEC), "summary_hash": digest("first approval"), "spec_version": 1}
    await repository.publish(room, specification_hash=digest(SPEC), summary_hash=digest("first approval"))
    room["summary"]["summary_hash"] = digest("new preview approval")
    saved = await repository.publish(room, specification_hash=digest(SPEC), summary_hash=digest("new preview approval"))
    assert saved["revision"] == 1
    snapshot = await repository.revision(UUID(room["id"]), 1)
    assert snapshot["summary_hash"] == digest("first approval")
    room["specification"]["instructions"] = "A different instruction"
    changed = digest(room["specification"])
    room["summary"]["spec_hash"] = changed
    # Definisi berubah: revisi baru dibuat dan snapshot revisi 1 tetap utuh.
    changed_save = await repository.publish(room, specification_hash=changed, summary_hash=digest("new preview approval"))
    assert changed_save["revision"] == 2
    original = await repository.revision(UUID(room["id"]), 1)
    assert original["specification_hash"] == digest(SPEC)
    assert original["summary_hash"] == digest("first approval")
