"""Kontrak HTTP perintah Studio, persetujuan revisi dan generasi laporan custom."""

from uuid import UUID
from pydantic import Field
from contracts.format_studio import StudioModel


class CreateStudioRoom(StudioModel):
    """Memakai UUID request untuk membuat room secara idempoten."""

    request_id: UUID


class StudioCommandRequest(StudioModel):
    """Mengikat command ke versi room dan identitas replay yang eksplisit."""

    request_id: UUID
    expected_version: int = Field(ge=1)


class StudioMessageRequest(StudioCommandRequest):
    """Menerima instruksi percakapan tanpa menerima spesifikasi jadi dari client."""

    text: str = Field(min_length=1, max_length=6000)


class StudioExampleRequest(StudioCommandRequest):
    """Menerima ID atau link arXiv yang dipilih manual maupun lewat Explore."""

    reference: str = Field(min_length=1, max_length=200)


class StudioPublishRequest(StudioCommandRequest):
    """Mengonfirmasi tepat ringkasan dan spesifikasi yang telah dilihat pengguna."""

    specification_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    summary_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class CustomReportRequest(StudioModel):
    """Mengunci identitas revisi format pada satu permintaan laporan biasa."""

    request_id: UUID
    paper_id: UUID
    format_id: UUID
    revision: int = Field(ge=1)


class StudioNameRequest(StudioModel):
    """Mengganti nama tampilan tanpa meminta model mengubah aturan format."""

    expected_version: int = Field(ge=1)
    name: str = Field(min_length=1, max_length=100)
