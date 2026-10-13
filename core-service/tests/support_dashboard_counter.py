"""Penyemaian PostgreSQL nyata untuk pengujian penghitung dashboard Core."""

from uuid import uuid4


def new_scope():
    """Membuat pasangan tenant dan pengguna terisolasi untuk satu pengujian."""
    return uuid4(), uuid4()


async def seed_scope(pool, tenant_id, user_id):
    """Menyimpan pengguna dan membership aktif pada database uji."""
    await pool.execute("INSERT INTO auth.users(id) VALUES ($1)", user_id)
    await pool.execute(
        "INSERT INTO memberships(id,tenant_id,user_id,role,status) VALUES($1,$2,$3,'owner','active')",
        uuid4(), tenant_id, user_id,
    )


async def seed_settings(pool, tenant_id, user_id):
    """Menyimpan zona waktu dan jadwal daily yang dipakai penghitung."""
    await pool.execute(
        """INSERT INTO user_settings(id,tenant_id,user_id,timezone,fetch_time,notification_time,reminder_time)
           VALUES($1,$2,$3,'Asia/Jakarta','06:00','09:00','20:00')""",
        uuid4(), tenant_id, user_id,
    )


async def seed_daily_slots(pool, tenant_id, user_id, *, names):
    """Menyimpan kategori dan slot aktif tanpa mengganti fixture suite lain."""
    for rank, name in enumerate(names, start=1):
        category_id = uuid4()
        await pool.execute(
            "INSERT INTO categories(id,tenant_id,user_id,name) VALUES($1,$2,$3,$4)",
            category_id, tenant_id, user_id, name,
        )
        await pool.execute(
            "INSERT INTO topic_slots(id,tenant_id,user_id,category_id,rank,is_active) VALUES($1,$2,$3,$4,$5,true)",
            uuid4(), tenant_id, user_id, category_id, rank,
        )
