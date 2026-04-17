"""
Structured JSON logging for ClassroomRAG.

Every log record is emitted as a single JSON object on stdout,
making it straightforward to ship to Loki, CloudWatch, or any
structured-log aggregator.

Fields present in every record
-------------------------------
  timestamp   ISO-8601 UTC timestamp
  level       DEBUG / INFO / WARNING / ERROR / CRITICAL
  logger      Logger name (module path)
  message     The formatted log message
  request_id  Unique per-request UUID (when set in context by middleware)

Additional fields are appended when callers pass them via extra={}:
  logger.info("rag_query", extra={"user_id": ..., "latency_ms": ...})

Sensitive data policy
---------------------
  - Passwords, tokens, and raw personal data must NEVER be passed
    to the logger.  Only email (as user_id identifier) is acceptable
    because it's already tracked in audit logs.
"""

import json
import logging
from datetime import datetime, timezone

from observability.context import get_request_id


# Keys that come from LogRecord internals — we skip them in the JSON output.
_SKIP_KEYS = frozenset({
    "args", "asctime", "created", "exc_info", "exc_text", "filename",
    "funcName", "levelname", "levelno", "lineno", "message", "module",
    "msecs", "msg", "name", "pathname", "process", "processName",
    "relativeCreated", "stack_info", "thread", "threadName",
    "taskName",  # Python 3.12+
})


class JsonFormatter(logging.Formatter):
    """Emit each LogRecord as a compact single-line JSON object."""

    def format(self, record: logging.LogRecord) -> str:
        # Merge positional args into the message string
        record.getMessage()

        obj: dict = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        # Inject ambient request_id (set by RequestTracingMiddleware)
        rid = get_request_id()
        if rid:
            obj["request_id"] = rid

        # Copy extra fields passed by the caller via extra={}
        for key, val in record.__dict__.items():
            if key not in _SKIP_KEYS and not key.startswith("_"):
                obj[key] = val

        # Append exception traceback if present
        if record.exc_info:
            obj["exception"] = self.formatException(record.exc_info)
        elif record.exc_text:
            obj["exception"] = record.exc_text

        return json.dumps(obj, default=str)


def setup_json_logging(level: str = "INFO") -> None:
    """
    Replace the root logger's handlers with the JSON formatter.
    Call once at application startup — before any request handling.

    Parameters
    ----------
    level : str
        Log level string: DEBUG / INFO / WARNING / ERROR.
        Defaults to INFO.  Override via LOG_LEVEL env var in caller.
    """
    formatter = JsonFormatter()

    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    root.handlers.clear()

    handler = logging.StreamHandler()
    handler.setFormatter(formatter)
    root.addHandler(handler)

    # Quiet noisy third-party libraries that would flood production logs
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("multipart").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
