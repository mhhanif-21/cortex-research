"""Backfill abstract translations for untranslated papers in PostgreSQL."""
from __future__ import annotations

import asyncio
import json
import os
import urllib.request
import asyncpg


async def run():
    db_url = os.environ.get("DATABASE_URL")
    if not db_url:
        raise RuntimeError("DATABASE_URL must be set")
    api_key = os.environ.get("AZURE_TRANSLATOR_API_KEY")
    if not api_key:
        raise RuntimeError("AZURE_TRANSLATOR_API_KEY must be set")
    region = os.environ.get("AZURE_TRANSLATOR_REGION", "")
    endpoint = os.environ.get("AZURE_TRANSLATOR_ENDPOINT", "https://api.cognitive.microsofttranslator.com/").rstrip("/")
    url = f"{endpoint}/translate?api-version=3.0&from=en&to=id"

    conn = await asyncpg.connect(db_url)
    try:
        rows = await conn.fetch(
            "SELECT id, arxiv_id, title, abstract_en FROM papers WHERE abstract_id IS NULL AND abstract_en IS NOT NULL AND length(trim(abstract_en)) > 0 ORDER BY created_at DESC"
        )
        print(f"Found {len(rows)} papers to translate.")
        if not rows:
            return

        batch_size = 5
        for i in range(0, len(rows), batch_size):
            batch = rows[i : i + batch_size]
            body = [{"Text": r["abstract_en"]} for r in batch]
            headers = {
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Ocp-Apim-Subscription-Key": api_key,
            }
            if region and region.lower() != "global":
                headers["Ocp-Apim-Subscription-Region"] = region

            req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
            data = None
            for attempt in range(5):
                try:
                    with urllib.request.urlopen(req, timeout=30.0) as resp:
                        data = json.loads(resp.read().decode("utf-8"))
                        break
                except urllib.error.HTTPError as err:
                    if err.code == 429 and attempt < 4:
                        wait_sec = 2.0 * (attempt + 1)
                        print(f"  [429 Rate Limit] Sleeping {wait_sec}s before retry...")
                        await asyncio.sleep(wait_sec)
                    else:
                        raise

            if data:
                for paper_row, trans_item in zip(batch, data):
                    translated_text = trans_item["translations"][0]["text"].strip()
                    await conn.execute(
                        "UPDATE papers SET abstract_id = $1, translation_status = 'azure_translate', updated_at = now(), version = version + 1 WHERE id = $2",
                        translated_text, paper_row["id"],
                    )
                    print(f"  [OK] {paper_row['arxiv_id']} -> {translated_text[:60]}...")
            print(f"Completed batch {i // batch_size + 1} ({min(i + batch_size, len(rows))}/{len(rows)})")
            await asyncio.sleep(1.0)
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(run())
