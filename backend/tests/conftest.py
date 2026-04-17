"""
pytest configuration shared by all test modules.
Sets up sys.path, loads .env files, and a session-scoped event loop so motor
connections remain valid across the full test run.
"""
import sys
import os
import asyncio
import pytest
from pathlib import Path

# Add backend root to path so imports like `from rag.generator import ...` work.
_BACKEND_ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, _BACKEND_ROOT)

# Load backend .env first, then frontend .env so REACT_APP_BACKEND_URL is available
# in any test module that reads it from os.environ.
from dotenv import load_dotenv as _load_dotenv
_load_dotenv(os.path.join(_BACKEND_ROOT, ".env"))
_frontend_env = Path(_BACKEND_ROOT).parent / "frontend" / ".env"
if _frontend_env.exists():
    _load_dotenv(str(_frontend_env), override=False)


@pytest.fixture(scope="session", autouse=True)
def clear_rate_limit_buckets_at_start():
    """
    Clear all Redis rate-limit buckets at the start of each test session.

    When all test suites run together, login and ingest calls from earlier
    test files can exhaust rate-limit buckets (auth: 10/60s, ingest: 10/3600s)
    causing later tests to fail with 429. Clearing at session start ensures a
    clean slate for every run.
    """
    try:
        import redis as _redis
        REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
        r = _redis.from_url(REDIS_URL, decode_responses=True, socket_connect_timeout=1)
        r.ping()
        keys = list(r.scan_iter("rl:*"))
        if keys:
            r.delete(*keys)
    except Exception:
        # Redis unavailable or no keys — ignore
        pass


@pytest.fixture(scope="session")
def event_loop():
    """Provide a single event loop for the entire pytest session.

    This prevents 'Event loop is closed' errors with motor (AsyncIOMotorClient)
    when multiple async tests run sequentially.
    """
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    yield loop
    loop.close()
