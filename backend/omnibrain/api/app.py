"""FastAPI app factory (safety baseline, Phase 0/1).

Creates the FastAPI application with all middleware, exception handlers,
and routes wired up. This is the entry point for Vercel Functions.
"""
from fastapi import Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from omnibrain.config import load_settings
from omnibrain.errors import ApiError
from omnibrain.telemetry import generate_request_id, log_request
from omnibrain.schemas import QuestionRequest, AnswerResponse
from omnibrain.utils import sse as _sse
from omnibrain.api.routes.health import router as health_router
from omnibrain.api.routes.ask import router as ask_router
from omnibrain.api.routes.meta import router as meta_router


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = load_settings()

    api = FastAPI(
        title="OmniBrain Backend",
        version="0.1.0",
        description="Production-grade backend for OmniBrain agentic RAG system",
    )

    # ---- CORS ----
    _origins = list(settings.allowed_origins)
    if not _origins and not settings.is_production:
        _origins = ["http://localhost:3000", "http://127.0.0.1:3000"]
    api.add_middleware(
        CORSMiddleware,
        allow_origins=_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    # ---- Rate limiter (in-memory sliding window, per client IP) ----
    class RateLimiter:
        def __init__(self, limit_per_minute: int, window_seconds: int = 60):
            self.limit = max(1, limit_per_minute)
            self.window_seconds = window_seconds
            self._hits: dict[str, list[float]] = {}

        def allow(self, key: str) -> tuple[bool, int, int]:
            """Return (allowed, remaining, retry_after_seconds)."""
            now = __import__("time").monotonic()
            hits = self._hits.setdefault(key, [])
            while hits and now - hits[0] > self.window_seconds:
                hits.pop(0)
            if len(hits) >= self.limit:
                retry_after = int(self.window_seconds - (now - hits[0])) + 1
                return False, 0, retry_after
            hits.append(now)
            return True, self.limit - len(hits), 0

    limiter = RateLimiter(settings.rate_limit_per_minute)

    def _client_ip(request: Request) -> str:
        return request.client.host if request.client else "unknown"

    def _ms_since(start: float) -> int:
        return int((__import__("time").monotonic() - start) * 1000)

    async def enforce_safety(request: Request) -> None:
        """Assign a request id and enforce the rate limit before handling."""
        request.state.request_id = generate_request_id()
        request.state.started_at = __import__("time").monotonic()
        allowed, remaining, retry_after = limiter.allow(_client_ip(request))
        request.state.rate_remaining = remaining
        if not allowed:
            raise ApiError(
                "RATE_LIMITED",
                "Too many requests. Please retry later.",
                status_code=429,
                retry_after=retry_after,
            )

    # ---- Routes ----
    api.include_router(health_router, tags=["health"])
    api.include_router(ask_router, dependencies=[Depends(enforce_safety)])
    api.include_router(meta_router, dependencies=[Depends(enforce_safety)])

    # ---- SSE encoder ----
    def _sse(payload: dict) -> str:
        return f"data: {json(payload)}\n\n"

    # ---- Exception handlers ----
    @api.exception_handler(ApiError)
    async def _handle_api_error(request: Request, exc: ApiError):
        request_id = getattr(request.state, "request_id", None) or generate_request_id()
        started = getattr(request.state, "started_at", None)
        latency = _ms_since(started) if started is not None else 0
        body = {"code": exc.code, "message": exc.message, "request_id": request_id}
        headers = {"X-Request-ID": request_id}
        if exc.retry_after is not None:
            body["retry_after"] = exc.retry_after
            headers["Retry-After"] = str(exc.retry_after)
        log_request(
            request_id=request_id,
            method=request.method,
            path=request.url.path,
            status=exc.status_code,
            latency_ms=latency,
            error_code=exc.code,
        )
        return JSONResponse(status_code=exc.status_code, content=body, headers=headers)

    @api.exception_handler(RequestValidationError)
    async def _handle_validation_error(request: Request, exc: RequestValidationError):
        request_id = getattr(request.state, "request_id", None) or generate_request_id()
        log_request(
            request_id=request_id,
            method=request.method,
            path=request.url.path,
            status=422,
            latency_ms=0,
            error_code="VALIDATION_ERROR",
        )
        return JSONResponse(
            status_code=422,
            content={"code": "VALIDATION_ERROR", "message": "Invalid request payload.",
                     "request_id": request_id},
            headers={"X-Request-ID": request_id},
        )

    @api.exception_handler(Exception)
    async def _handle_unexpected(request: Request, exc: Exception):
        request_id = getattr(request.state, "request_id", None) or generate_request_id()
        import logging
        logging.getLogger("omnibrain").exception(
            "unhandled error request_id=%s", request_id
        )
        log_request(
            request_id=request_id,
            method=request.method,
            path=request.url.path,
            status=500,
            latency_ms=0,
            error_code="INTERNAL",
        )
        return JSONResponse(
            status_code=500,
            content={"code": "INTERNAL", "message": "An unexpected error occurred.",
                     "request_id": request_id},
            headers={"X-Request-ID": request_id},
        )

    # Attach helpers to the api object for use in routes
    api.limiter = limiter
    api._sse = _sse

    return api