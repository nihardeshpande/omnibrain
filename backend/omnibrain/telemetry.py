"""Structured, secret-free audit logging (safety baseline, Phase 0/1).

One JSON line per request. Deliberately excludes the raw question text, PII,
and any secret so logs are safe to retain.
"""
import json
import logging
import sys
import uuid

_logger = logging.getLogger("omnibrain.audit")
if not _logger.handlers:
    _handler = logging.StreamHandler(sys.stdout)
    _handler.setFormatter(logging.Formatter("%(message)s"))
    _logger.addHandler(_handler)
    _logger.setLevel(logging.INFO)
    _logger.propagate = False


def generate_request_id() -> str:
    """Generate a unique request ID for tracking."""
    return uuid.uuid4().hex


def log_request(
    *,
    request_id: str,
    method: str,
    path: str,
    status: int,
    latency_ms: int,
    route: str | None = None,
    guardrail_verdict: str | None = None,
    error_code: str | None = None,
) -> None:
    """Emit one structured JSON log line per request."""
    entry = {
        "request_id": request_id,
        "method": method,
        "path": path,
        "status": status,
        "latency_ms": latency_ms,
        "route": route,
        "guardrail_verdict": guardrail_verdict,
        "error_code": error_code,
    }
    try:
        _logger.info(json.dumps(entry, separators=(",", ":")))
    except Exception:  # logging must never break a request
        print(f"audit log failure: {entry}", file=sys.stderr)