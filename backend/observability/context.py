"""
Request-scoped context variables for async propagation in ClassroomRAG.

Usage
-----
# Set at request start (middleware):
    set_request_id("abc-1234")

# Read anywhere in the same async call chain:
    rid = get_request_id()

# Celery tasks: pass request_id as a task argument or read from the
# MongoDB job document (request_id is stored there at enqueue time).
"""

import uuid
from contextvars import ContextVar

_request_id: ContextVar[str] = ContextVar("request_id", default="")


def set_request_id(rid: str) -> None:
    """Store the request ID in the current async context."""
    _request_id.set(rid)


def get_request_id() -> str:
    """Return the request ID for the current async context, or '' if not set."""
    return _request_id.get()


def new_request_id() -> str:
    """Generate a fresh UUID-based request ID."""
    return str(uuid.uuid4())
