"""Penyemaian ledger laporan beserta job nyata untuk pengujian kuota produksi."""

from uuid import uuid4

from persistence.report_admission import report_day


async def seed_report_usage(conn, tenant, user, units):
    """Menyisipkan job historis dan unit laporannya tanpa mencampur ledger provider."""
    day = await report_day(conn, tenant, user)
    for _ in range(units):
        job_id = uuid4()
        await conn.execute(
            """INSERT INTO job_queue(job_id,tenant_id,user_id,job_type,business_key,idempotency_key,status)
               VALUES($1,$2,$3,'report_generation_v2',$4,$4,'succeeded')""",
            job_id, tenant, user, str(uuid4()),
        )
        await conn.execute(
            "INSERT INTO report_admissions(job_id,tenant_id,user_id,local_date) VALUES($1,$2,$3,$4)",
            job_id, tenant, user, day,
        )
