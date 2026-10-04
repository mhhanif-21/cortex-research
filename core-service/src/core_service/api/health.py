from fastapi import APIRouter

router = APIRouter()


@router.get("/health", summary="Health check endpoint")
async def health_check():
    return {"status": "ok"}


@router.get("/version", summary="Version endpoint")
async def version():
    return {"version": "1.0.0"}
