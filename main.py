import asyncio
import json
import logging
import time
import uuid
from collections import defaultdict, deque

from dotenv import load_dotenv

load_dotenv()

from fastapi import Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

from audit import log_request
from config import load_settings
from errors import ApiError

settings = load_settings()

api = FastAPI()
app = api  # Vercel's FastAPI preset looks for an `app` object in main.py.

_logger = logging.getLogger("omnibrain")


# --------------------------------------------------------------------------
# Rate limiting (in-memory sliding window, per client IP)
# --------------------------------------------------------------------------
class RateLimiter:
    def __init__(self, limit_per_minute: int, window_seconds: int = 60):
        self.limit = max(1, limit_per_minute)
        self.window_seconds = window_seconds
        self._hits: dict[str, deque] = defaultdict(deque)

    def allow(self, key: str) -> tuple[bool, int, int]:
        """Return (allowed, remaining, retry_after_seconds)."""
        now = time.monotonic()
        hits = self._hits[key]
        while hits and now - hits[0] > self.window_seconds:
            hits.popleft()
        if len(hits) >= self.limit:
            retry_after = int(self.window_seconds - (now - hits[0])) + 1
            return False, 0, retry_after
        hits.append(now)
        return True, self.limit - len(hits), 0


limiter = RateLimiter(settings.rate_limit_per_minute)


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _ms_since(start: float) -> int:
    return int((time.monotonic() - start) * 1000)


async def enforce_safety(request: Request) -> None:
    """Assign a request id and enforce the rate limit before handling."""
    request.state.request_id = uuid.uuid4().hex
    request.state.started_at = time.monotonic()
    allowed, remaining, retry_after = limiter.allow(_client_ip(request))
    request.state.rate_remaining = remaining
    if not allowed:
        raise ApiError(
            "RATE_LIMITED",
            "Too many requests. Please retry later.",
            status_code=429,
            retry_after=retry_after,
        )


# --------------------------------------------------------------------------
# CORS (allowlist; no wildcard in production)
# --------------------------------------------------------------------------
_origins = list(settings.allowed_origins)
if not _origins and not settings.is_production:
    _origins = ["http://localhost:3000", "http://127.0.0.1:3000"]
api.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


# --------------------------------------------------------------------------
# Schemas
# --------------------------------------------------------------------------
class QuestionRequest(BaseModel):
    question: str


class AnswerResponse(BaseModel):
    answer: str
    route: str
    sql_query: str | None = None
    image_used: str | None = None
    source_pages: list | None = None
    error_code: str | None = None


def _validated_question(payload: QuestionRequest) -> str:
    question = payload.question
    if not question or not question.strip():
        raise ApiError("VALIDATION_ERROR", "The 'question' field must not be empty.", 422)
    if len(question) > settings.question_max_length:
        raise ApiError(
            "VALIDATION_ERROR",
            f"The 'question' field must be at most {settings.question_max_length} characters.",
            422,
        )
    return question.strip()


def _apply_rate_headers(response: Response, request: Request, request_id: str) -> None:
    response.headers["X-Request-ID"] = request_id
    response.headers["X-RateLimit-Limit"] = str(limiter.limit)
    response.headers["X-RateLimit-Remaining"] = str(getattr(request.state, "rate_remaining", 0))


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload)}\n\n"


# --------------------------------------------------------------------------
# Routes
# --------------------------------------------------------------------------
@api.get("/health")
def health():
    return {"status": "ok"}


@api.post("/ask", response_model=AnswerResponse, dependencies=[Depends(enforce_safety)])
async def ask_question(request: Request, payload: QuestionRequest, response: Response):
    question = _validated_question(payload)
    request_id = request.state.request_id
    start = time.monotonic()

    try:
        from agent_graph import app as agent_app

        result = await asyncio.wait_for(
            asyncio.to_thread(agent_app.invoke, {"question": question}),
            timeout=settings.request_timeout_seconds,
        )
    except asyncio.TimeoutError:
        raise ApiError("TIMEOUT", "The request took too long to complete.", 504)
    except ApiError:
        raise
    except Exception:
        _logger.exception("ask failed request_id=%s", request_id)
        raise ApiError("INTERNAL", "An unexpected error occurred.", 500)

    log_request(request_id=request_id, method="POST", path="/ask", status=200,
                latency_ms=_ms_since(start), route=result.get("route"),
                error_code=result.get("error_code"))
    _apply_rate_headers(response, request, request_id)
    return AnswerResponse(
        answer=result["answer"],
        route=result["route"],
        sql_query=result.get("sql_query"),
        image_used=result.get("image_used"),
        source_pages=result.get("source_pages"),
        error_code=result.get("error_code"),
    )


# Streaming endpoint using Server-Sent Events
@api.post("/ask/stream", dependencies=[Depends(enforce_safety)])
async def ask_question_stream(request: Request, payload: QuestionRequest):
    question = _validated_question(payload)
    request_id = request.state.request_id

    async def generate():
        start = time.monotonic()
        try:
            # Run the blocking graph off the event loop, bounded by a timeout.
            from agent_graph import app as agent_app

            result = await asyncio.wait_for(
                asyncio.to_thread(agent_app.invoke, {"question": question}),
                timeout=settings.request_timeout_seconds,
            )
        except asyncio.TimeoutError:
            log_request(request_id=request_id, method="POST", path="/ask/stream", status=504,
                        latency_ms=_ms_since(start), error_code="TIMEOUT")
            yield _sse({"type": "error", "code": "TIMEOUT",
                        "message": "The request took too long to complete.",
                        "request_id": request_id})
            return
        except Exception:
            _logger.exception("stream failed request_id=%s", request_id)
            log_request(request_id=request_id, method="POST", path="/ask/stream", status=500,
                        latency_ms=_ms_since(start), error_code="INTERNAL")
            yield _sse({"type": "error", "code": "INTERNAL",
                        "message": "An unexpected error occurred.",
                        "request_id": request_id})
            return

        answer = result["answer"]
        words = answer.split()

        for i, word in enumerate(words):
            chunk = word + (" " if i < len(words) - 1 else "")
            yield _sse({"type": "token", "content": chunk})

        yield _sse({
            "type": "complete",
            "route": result["route"],
            "sql_query": result.get("sql_query"),
            "image_used": result.get("image_used"),
            "source_pages": result.get("source_pages"),
            "error_code": result.get("error_code"),
        })
        log_request(request_id=request_id, method="POST", path="/ask/stream", status=200,
                    latency_ms=_ms_since(start), route=result.get("route"),
                    error_code=result.get("error_code"))

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            "X-Request-ID": request_id,
            "X-RateLimit-Limit": str(limiter.limit),
            "X-RateLimit-Remaining": str(getattr(request.state, "rate_remaining", 0)),
        },
    )


# --------------------------------------------------------------------------
# Typed error handlers (no internal detail leaks)
# --------------------------------------------------------------------------
@api.exception_handler(ApiError)
async def _handle_api_error(request: Request, exc: ApiError):
    request_id = getattr(request.state, "request_id", None) or uuid.uuid4().hex
    started = getattr(request.state, "started_at", None)
    latency = _ms_since(started) if started is not None else 0
    body = {"code": exc.code, "message": exc.message, "request_id": request_id}
    headers = {"X-Request-ID": request_id}
    if exc.retry_after is not None:
        body["retry_after"] = exc.retry_after
        headers["Retry-After"] = str(exc.retry_after)
    log_request(request_id=request_id, method=request.method, path=request.url.path,
                status=exc.status_code, latency_ms=latency, error_code=exc.code)
    return JSONResponse(status_code=exc.status_code, content=body, headers=headers)


@api.exception_handler(RequestValidationError)
async def _handle_validation_error(request: Request, exc: RequestValidationError):
    request_id = getattr(request.state, "request_id", None) or uuid.uuid4().hex
    log_request(request_id=request_id, method=request.method, path=request.url.path,
                status=422, latency_ms=0, error_code="VALIDATION_ERROR")
    return JSONResponse(
        status_code=422,
        content={"code": "VALIDATION_ERROR", "message": "Invalid request payload.",
                 "request_id": request_id},
        headers={"X-Request-ID": request_id},
    )


@api.exception_handler(Exception)
async def _handle_unexpected(request: Request, exc: Exception):
    request_id = getattr(request.state, "request_id", None) or uuid.uuid4().hex
    _logger.exception("unhandled error request_id=%s", request_id)
    log_request(request_id=request_id, method=request.method, path=request.url.path,
                status=500, latency_ms=0, error_code="INTERNAL")
    return JSONResponse(
        status_code=500,
        content={"code": "INTERNAL", "message": "An unexpected error occurred.",
                 "request_id": request_id},
        headers={"X-Request-ID": request_id},
    )
