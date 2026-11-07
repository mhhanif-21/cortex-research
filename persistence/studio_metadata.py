"""Mutasi nama deterministik yang mempertahankan identitas konten dan checkpoint Studio."""

import json
from contracts.format_studio_identity import canonical_hash


def content_identity(specification: dict, source_hash: str, feedback) -> str:
    """Menghitung identitas isi tanpa menganggap nama tampilan sebagai aturan penulisan."""
    return canonical_hash({'spec': {key: value for key, value in specification.items() if key != 'name'},
                           'source_hash': source_hash, 'feedback': feedback})


async def rename_room(repository, identifier, name: str, expected_version: int) -> dict:
    """Mengganti nama dengan CAS, menjaga checkpoint dan membatalkan ringkasan lama."""
    from persistence.format_studio import StudioConflictError

    async with repository.pool.acquire() as conn:
        async with conn.transaction():
            room = await repository.room(identifier, executor=conn, lock=True)
            specification = room.get('specification')
            current = specification['name'] if specification else room.get('name')
            if current == name:
                return room
            if room['version'] != expected_version:
                raise StudioConflictError('Room changed; reload before renaming')
            busy = await conn.fetchval("""SELECT 1 FROM format_studio_commands c JOIN job_queue j ON j.job_id=c.id
                WHERE c.room_id=$1 AND c.status IN ('queued','running') AND j.status NOT IN ('failed','cancelled')""", identifier)
            if busy:
                raise StudioConflictError('Wait until the current command finishes')
            if specification:
                for run in room['runs'].values():
                    if run['spec_version'] == room['spec_version']:
                        run.setdefault('content_identity', content_identity(specification, run['source_hash'], run.get('user_feedback')))
                specification['name'] = name
            room['name'] = name
            room['summary'] = None
            if room['state'] in {'published', 'awaiting_confirmation'}:
                room['state'] = 'preview_ready'
            room['version'] = await conn.fetchval("""UPDATE format_studio_rooms
                SET state_json=$1::jsonb,version=version+1,updated_at=now()
                WHERE id=$2 AND tenant_id=$3 AND user_id=$4 RETURNING version""",
                json.dumps(room), identifier, repository.tenant, repository.user)
            return room
