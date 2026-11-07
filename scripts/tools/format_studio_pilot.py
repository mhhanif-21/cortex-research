"""Menjalankan satu aksi API Studio lokal agar feedback pilot ditentukan dari hasil nyata."""

import argparse
import asyncio
import json
import os
import time
from pathlib import Path
from uuid import uuid4

import httpx

from compute_worker.service.format_studio.conversation import StudioConversation
from compute_worker.service.format_studio.local_api import create_local_app
from compute_worker.service.format_studio.provider import StudioProvider
from compute_worker.service.format_studio.sources import StudioSources
from compute_worker.service.format_studio.storage import StudioStore


async def execute(request_path: Path, root: Path) -> int:
    """Mengirim pesan melalui API nyata dan menyimpan respons lengkap sebagai bukti lokal."""
    request = json.loads(request_path.read_text())
    store = StudioStore(root)
    owner_file = root / "owner.json"
    if not owner_file.exists():
        owner_file.write_text(json.dumps({"id": str(uuid4())}))
        owner_file.chmod(0o600)
    owner = json.loads(owner_file.read_text())["id"]
    provider = StudioProvider(max_calls=30, min_interval_seconds=6)
    histories = sorted((root / "provider").glob("*.json")) if (root / "provider").exists() else []
    histories = [path for path in histories if path.stem.isdigit()]
    if histories:
        health = json.loads(histories[-1].read_text())
        provider.cooldowns = health.get("cooldowns", health)
        provider.failures = health.get("failures", {model: 1 for model in provider.cooldowns})
        provider.failure_kinds = health.get("failure_kinds", {})
        provider.last_request_at = health.get("last_request_at", 0.0)
    service = StudioConversation(store, StudioSources(store), provider)
    room = request.get("room_id")
    action = request["action"]
    methods = {
        "create": ("POST", "/rooms", {}),
        "get": ("GET", f"/rooms/{room}", {}),
        "attach": ("POST", f"/rooms/{room}/examples", {"reference": request.get("reference")}),
        "chat": ("POST", f"/rooms/{room}/messages", {"text": request.get("message"), "request_id": request.get("request_id", str(uuid4()))}),
        "continue": ("POST", f"/rooms/{room}/continue", {}),
        "report": ("POST", f"/rooms/{room}/reports", {"paper_id": request.get("paper_id")}),
    }
    if action not in methods:
        raise ValueError("Unknown pilot action")
    method, path, body = methods[action]
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_local_app(service, owner)), base_url="http://localhost") as client:
        response = await client.request(method, path, json=body)
        if action == "create" and response.is_success:
            for reference in request.get("examples", []):
                room_id = response.json()["id"]
                response = await client.post(f"/rooms/{room_id}/examples", json={"reference": reference})
                if response.is_error:
                    break
    store.artifacts.put_immutable(
        key=f"provider/{time.time_ns()}.json", payload=json.dumps({"cooldowns": provider.cooldowns, "failures": provider.failures, "failure_kinds": provider.failure_kinds, "last_request_at": provider.last_request_at}).encode(),
        content_type="application/json", metadata={},
    )
    output = {"http_status": response.status_code, "response": response.json(),
              "provider_attempts": provider.ledger, "validation_errors": provider.validation_errors,
              "provider_limits": provider.last_failure}
    result_path = request_path.with_suffix(".response.json")
    result_path.write_text(json.dumps(output, ensure_ascii=False, indent=2))
    result_path.chmod(0o600)
    payload = output["response"]
    print(json.dumps({"http_status": response.status_code, "room_id": payload.get("id"),
                      "state": payload.get("state"), "spec_version": payload.get("spec_version"),
                      "response_path": str(result_path), "provider_calls": len(provider.ledger)}, ensure_ascii=False), flush=True)
    for message in payload.get("messages", [])[-3:]:
        print(f'{message["role"]}: {message["text"][:2500]}', flush=True)
    if response.is_error:
        print(json.dumps(payload, ensure_ascii=False), flush=True)
        return 2
    return 0


def main() -> int:
    """Membatasi entry point pada root proyek serta konfigurasi provider yang tersedia."""
    parser = argparse.ArgumentParser(description="Local backend Format Studio pilot")
    parser.add_argument("--request", required=True)
    parser.add_argument("--root", default="diagnostics/format-studio-local")
    arguments = parser.parse_args()
    workspace = Path.cwd().resolve()
    request_path, root = Path(arguments.request).resolve(), Path(arguments.root).resolve()
    if not request_path.is_relative_to(workspace) or not root.is_relative_to(workspace):
        raise ValueError("Pilot files must remain inside the project")
    if not os.getenv("GEMINI_API_KEY", "").strip():
        print("Studio pilot blocked: GEMINI_API_KEY is not configured")
        return 2
    return asyncio.run(execute(request_path, root))


if __name__ == "__main__":
    raise SystemExit(main())
