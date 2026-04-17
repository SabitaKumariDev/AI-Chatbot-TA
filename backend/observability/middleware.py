"""
Pure-ASGI request-tracing middleware for ClassroomRAG.

Responsibilities
----------------
1. Read or generate an X-Request-ID for every incoming HTTP request.
2. Store it in contextvars so every log call in the same request inherits it.
3. Inject X-Request-ID into the response headers.
4. Emit a structured access log (JSON, via the JsonFormatter) on completion.
5. Increment Prometheus HTTP counters and latency histograms.

Why pure ASGI instead of BaseHTTPMiddleware?
--------------------------------------------
FastAPI's BaseHTTPMiddleware buffers the response body, which breaks
Server-Sent Events (SSE) streaming.  By implementing the ASGI interface
directly and wrapping only the `send` callable, we leave the response
body stream completely untouched.
"""

import re
import time
import uuid
import logging
from typing import Callable

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Receive, Scope, Send

from observability.context import set_request_id
from observability.metrics import (
    http_requests_total,
    http_request_duration_seconds,
    http_errors_total,
)

logger = logging.getLogger("classrag.request")

# Patterns used to normalise URL paths into low-cardinality Prometheus labels
_UUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
    re.IGNORECASE,
)
_LONG_HEX_RE = re.compile(r"/[0-9a-fA-F]{20,}")


def _normalise_path(path: str) -> str:
    """
    Replace variable path segments with placeholders.

    Examples
    --------
    /api/jobs/550e8400-e29b-41d4-a716-446655440000  →  /api/jobs/{id}
    /api/conversations/{id}/messages                →  /api/conversations/{id}/messages
    """
    path = _UUID_RE.sub("{id}", path)
    path = _LONG_HEX_RE.sub("/{id}", path)
    return path


class RequestTracingMiddleware:
    """
    Pure-ASGI middleware that handles request tracing and HTTP metrics.

    Registered via::

        app.add_middleware(RequestTracingMiddleware)

    It becomes the outermost layer of the ASGI stack (runs first on request,
    last on response) so it captures the full latency including CORS handling.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # Only instrument HTTP connections; pass through WebSocket / lifespan.
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # ── 1. Extract or generate request ID ─────────────────────────────
        raw_headers = dict(scope.get("headers", []))
        existing = raw_headers.get(b"x-request-id", b"").decode("latin-1")
        request_id = existing or str(uuid.uuid4())
        set_request_id(request_id)

        path: str = scope.get("path", "")
        method: str = scope.get("method", "UNKNOWN")
        endpoint = _normalise_path(path)

        start = time.monotonic()
        status_holder: list[int] = [500]

        # ── 2. Wrap send to capture status code + inject response header ──
        async def send_with_tracing(message: dict) -> None:
            if message["type"] == "http.response.start":
                status_holder[0] = message.get("status", 500)
                # Append X-Request-ID to response headers (copy-on-write)
                mh = MutableHeaders(scope=message)
                mh.append("X-Request-ID", request_id)
            await send(message)

        # ── 3. Call the next ASGI app ──────────────────────────────────────
        try:
            await self.app(scope, receive, send_with_tracing)
        except Exception:
            raise
        finally:
            duration_s = time.monotonic() - start
            sc = status_holder[0]

            # Skip self-instrumentation of the /api/metrics scrape endpoint
            if endpoint != "/api/metrics":
                http_requests_total.labels(
                    endpoint=endpoint,
                    method=method,
                    status_code=str(sc),
                ).inc()
                http_request_duration_seconds.labels(
                    endpoint=endpoint,
                    method=method,
                ).observe(duration_s)
                if sc >= 400:
                    http_errors_total.labels(
                        endpoint=endpoint,
                        error_type="client_error" if sc < 500 else "server_error",
                    ).inc()

            # ── 4. Structured access log ───────────────────────────────────
            logger.info(
                "http_request",
                extra={
                    "method": method,
                    "endpoint": endpoint,
                    "status_code": sc,
                    "duration_ms": round(duration_s * 1000, 2),
                },
            )
