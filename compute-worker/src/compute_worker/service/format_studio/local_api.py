"""API pilot lokal Studio yang sengaja tidak didaftarkan pada aplikasi produksi."""

from fastapi import FastAPI
from pydantic import BaseModel, Field, ConfigDict

from .storage import StudioBusyError


class ChatRequest(BaseModel):
    """Menerima pesan pengguna dan kunci idempotency tanpa spesifikasi buatan runner."""

    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=6000)
    request_id: str


class ExampleRequest(BaseModel):
    """Menerima referensi arXiv sesuai parser bersama."""

    model_config = ConfigDict(extra="forbid")
    reference: str = Field(min_length=1, max_length=200)


class ReportRequest(BaseModel):
    """Menguji mode laporan biasa dari format yang telah dipublikasikan lokal."""

    model_config = ConfigDict(extra="forbid")
    paper_id: str


def create_local_app(service, owner_id: str) -> FastAPI:
    """Membangun API pemilik lokal tetap untuk ASGI pilot tanpa membuka akses cloud."""
    app = FastAPI(title="Local Format Studio Pilot")

    @app.exception_handler(ValueError)
    async def invalid_request(request, error):
        """Memetakan konflik domain tanpa menampilkan isi provider atau rahasia."""
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=409, content={"error": str(error)[:250]})

    @app.exception_handler(FileNotFoundError)
    async def not_found(request, error):
        """Menyembunyikan detail path lokal pada resource yang tidak ditemukan."""
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=404, content={"error": "Resource not found"})

    @app.exception_handler(StudioBusyError)
    async def busy(request, error):
        """Mencegah duplikasi request pada satu room yang masih berjalan."""
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=409, content={"error": "Room is processing another request"})

    @app.post("/rooms", status_code=201)
    async def create_room():
        """Membuat room kosong milik operator pilot lokal."""
        return service.store.create(owner_id)

    @app.get("/rooms/{room_id}")
    async def get_room(room_id: str):
        """Membaca ulang room dari artefak persisten, bukan cache aplikasi."""
        return service.store.load(owner_id, room_id)

    @app.post("/rooms/{room_id}/examples")
    async def attach_example(room_id: str, body: ExampleRequest):
        """Mengikat sumber arXiv nyata tanpa menjalankan submit riset biasa."""
        return await service.attach(owner_id, room_id, body.reference)

    @app.post("/rooms/{room_id}/messages")
    async def send_message(room_id: str, body: ChatRequest):
        """Mengirim pesan ke pengendali percakapan dan provider yang sama dengan pilot."""
        return await service.chat(owner_id, room_id, body.text, body.request_id)

    @app.post("/rooms/{room_id}/continue")
    async def continue_room(room_id: str):
        """Melanjutkan hanya pekerjaan Studio yang memenuhi syarat resume."""
        return await service.continue_room(owner_id, room_id)

    @app.post("/rooms/{room_id}/reports")
    async def generate_report(room_id: str, body: ReportRequest):
        """Memulai laporan biasa dari revisi format tersimpan tanpa resume parsial."""
        with service.store.exclusive(owner_id, room_id):
            room = service.store.load(owner_id, room_id)
            if not room["published"] or body.paper_id not in room["examples"]:
                raise ValueError("A saved format and an attached source are required")
            return await service.pipeline.generate(
                room, body.paper_id, mode="report", specification_data=room["published"]["specification"],
                spec_version=room["published"]["revision"],
            )

    return app
