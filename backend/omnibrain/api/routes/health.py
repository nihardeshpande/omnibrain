"""Health check route (safety baseline, Phase 0/1).

GET /health — liveness check, no authentication required.
"""
from fastapi import APIRouter

router = APIRouter()


@router.get("/health", include_in_schema=False)
def health():
    """Liveness check endpoint."""
    return {"status": "ok"}