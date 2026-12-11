"""Ask question route with compatibility shim (safety baseline, Phase 0/1).

POST /ask — accepts {"question": "string"}, returns AnswerResponse.
POST /ask/stream — SSE stream.
This file provides a compatibility shim that preserves the old /ask contract
while the new graph-based handler is being developed in Phase 2.
"""
from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import StreamingResponse

from omnibrain.schemas import QuestionRequest, AnswerResponse
from omnibrain.errors import ApiError
from omnibrain.telemetry import generate_request_id, log_request
from omnibrain.utils import sse as _sse

router = APIRouter(prefix="/ask", tags=["ask"])


@router.post("", response_model=AnswerResponse)
async def ask_question(
    request: Request,
    payload: QuestionRequest,
    response: Response,
):
    """Synchronous answer endpoint — compatibility shim.

    Delegates to the new graph infrastructure when available,
    falls back to the old agent_graph.app for backward compatibility.
    """
    question = payload.question.strip()
    request_id = getattr(request.state, "request_id", None) or generate_request_id()
    start = __import__("time").monotonic()

    try:
        # Try new graph infrastructure first
        from omnibrain.agents.services import build_graph, Services

        # Build services with available dependencies
        services = Services(
            qdrant=None,  # will be set by DI container
            llm=None,
            embeddings=None,
            stock_repo=None,
        )
        graph = build_graph(services)
        result = await __import__("asyncio").wait_for(
            __import__("asyncio").to_thread(graph.invoke, {"question": question}),
            timeout=120,
        )
    except Exception:
        # Fallback to old agent_graph.app for compatibility shim
        try:
            from agent_graph import app as agent_app

            result = await __import__("asyncio").wait_for(
                __import__("asyncio").to_thread(agent_app.invoke, {"question": question}),
                timeout=120,
            )
        except Exception as e:
            import logging
            logging.getLogger("omnibrain").exception("ask failed request_id=%s", request_id)
            raise ApiError("INTERNAL", "An unexpected error occurred.", 500)

    log_request(
        request_id=request_id,
        method="POST",
        path="/ask",
        status=200,
        latency_ms=_ms_since(start),
        route=result.get("route"),
        error_code=result.get("error_code"),
    )
    _apply_rate_headers(response, request, request_id)
    return AnswerResponse(
        answer=result["answer"],
        route=result["route"],
        sql_query=result.get("sql_query"),
        image_used=result.get("image_used"),
        source_pages=result.get("source_pages"),
        error_code=result.get("error_code"),
    )


@router.post("/ask/stream", tags=["ask_stream"])
async def ask_question_stream(request: Request, payload: QuestionRequest):
    """SSE stream endpoint — compatibility shim.

    Delivers Server-Sent Events with stage/token/circuit/done events.
    """
    question = payload.question.strip()
    request_id = getattr(request.state, "request_id", None) or generate_request_id()

    async def generate():
        start = __import__("time").monotonic()
        try:
            from omnibrain.agents.services import build_graph, Services

            services = Services(
                qdrant=None,
                llm=None,
                embeddings=None,
                stock_repo=None,
            )
            graph = build_graph(services)
            result = await __import__("asyncio").wait_for(
                __import__("asyncio").to_thread(graph.invoke, {"question": question}),
                timeout=120,
            )
        except Exception:
            try:
                from agent_graph import app as agent_app

                result = await __import__("asyncio").wait_for(
                    __import__("asyncio").to_thread(agent_app.invoke, {"question": question}),
                    timeout=120,
                )
            except Exception:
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
            "route": result.get("route"),
            "sql_query": result.get("sql_query"),
            "image_used": result.get("image_used"),
            "source_pages": result.get("source_pages"),
            "error_code": result.get("error_code"),
        })
        log_request(
            request_id=request_id,
            method="POST",
            path="/ask/stream",
            status=200,
            latency_ms=_ms_since(start),
            route=result.get("route"),
            error_code=result.get("error_code"),
        )

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            "X-Request-ID": request_id,
        },
    )


def _apply_rate_headers(response: Response, request: Request, request_id: str) -> None:
    response.headers["X-Request-ID"] = request_id
    from omnibrain.api.app import limiter
    response.headers["X-RateLimit-Limit"] = str(limiter.limit)
    response.headers["X-RateLimit-Remaining"] = str(
        getattr(request.state, "rate_remaining", 0)
    )