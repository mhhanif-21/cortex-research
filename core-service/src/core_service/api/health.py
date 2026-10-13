"""Endpoint health dan kesiapan layanan inti."""

from fastapi import APIRouter

router = APIRouter()


@router.get("/health", summary="Health check endpoint")
async def health_check():
    """Mengembalikan status kesehatan layanan."""
    return {"status": "ok"}


@router.get("/version", summary="Version endpoint")
async def version():
    """Mengembalikan versi layanan core."""
    return {"version": "1.0.0"}
