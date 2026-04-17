"""
Redis-backed sliding window rate limiter for ClassroomRAG.

Design
------
- Algorithm   : Sliding window via Redis ZSET (timestamp-scored members)
- Auth routes : Per-IP (X-Forwarded-For → remote_addr fallback)
- Other routes: Per authenticated user email
- Degradation : If Redis is unreachable, all requests are allowed (logged)
- Bypass      : Set RATE_LIMIT_ENABLED=false to disable (useful in CI)

Key format    : rl:{endpoint_class}:{ip_or_email}

Endpoint classes & default limits
----------------------------------
  auth    → 10 req / 60 s   per IP   (brute-force / credential-stuffing guard)
  ask     → 20 req / 60 s   per user (LLM cost guard)
  ingest  → 10 req / 3600 s per user (file-processing quota)
  jobs    → 120 req / 60 s  per user (polling-friendly but bounded)

All limits & windows are configurable via environment variables.

Usage in server.py
------------------
    from rate_limiter import ip_rate_limit, user_rate_limit

    @router.post("/auth/login", dependencies=[Depends(ip_rate_limit("auth"))])
    async def login(...): ...

    @router.post("/ask/stream", dependencies=[Depends(user_rate_limit("ask"))])
    async def stream(...): ...
"""

import os
import time
import uuid
import logging
from typing import Optional, Tuple

import redis as _redis
from fastapi import Depends, HTTPException, Request

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Config helpers
# ---------------------------------------------------------------------------

def _load_limits() -> dict:
    """Load per-class (limit, window) pairs from environment variables."""
    return {
        "auth":   (int(os.environ.get("RATE_LIMIT_AUTH_REQUESTS",   "10")),
                   int(os.environ.get("RATE_LIMIT_AUTH_WINDOW",      "60"))),
        "ask":    (int(os.environ.get("RATE_LIMIT_ASK_REQUESTS",     "20")),
                   int(os.environ.get("RATE_LIMIT_ASK_WINDOW",       "60"))),
        "ingest": (int(os.environ.get("RATE_LIMIT_INGEST_REQUESTS",  "10")),
                   int(os.environ.get("RATE_LIMIT_INGEST_WINDOW",    "3600"))),
        "jobs":   (int(os.environ.get("RATE_LIMIT_JOBS_REQUESTS",    "120")),
                   int(os.environ.get("RATE_LIMIT_JOBS_WINDOW",      "60"))),
    }


def _is_enabled() -> bool:
    return os.environ.get("RATE_LIMIT_ENABLED", "true").lower() not in ("false", "0", "no")


# ---------------------------------------------------------------------------
# Core rate limiter
# ---------------------------------------------------------------------------

class RateLimiter:
    """Sliding window rate limiter backed by Redis ZSET."""

    def __init__(self, redis_url: str) -> None:
        try:
            self._r = _redis.from_url(
                redis_url, decode_responses=True, socket_connect_timeout=1
            )
            self._r.ping()
            self._available = True
            logger.info("RateLimiter: connected to Redis")
        except Exception as exc:
            self._available = False
            logger.warning(
                "RateLimiter: Redis unavailable — rate limiting DISABLED. %s", exc
            )

    # ── Identifier helpers ─────────────────────────────────────────────────

    @staticmethod
    def user_id(email: str) -> str:
        return f"user:{email}"

    @staticmethod
    def ip_id(request: Request) -> str:
        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            ip = forwarded.split(",")[0].strip()
        else:
            ip = request.client.host if request.client else "unknown"
        return f"ip:{ip}"

    # ── Sliding window check ───────────────────────────────────────────────

    def check(
        self,
        endpoint_class: str,
        identifier: str,
        limit: int,
        window: int,
    ) -> Tuple[bool, int]:
        """
        Check whether `identifier` is within the rate limit for `endpoint_class`.

        Returns (is_allowed, retry_after_seconds).
        retry_after is 0 when the request is allowed.

        Thread/process safety: uses a pipeline to minimise race window.
        On any Redis error, allows the request and logs a warning.
        """
        if not self._available:
            return True, 0

        key = f"rl:{endpoint_class}:{identifier}"
        now = time.time()
        window_start = now - window
        member = str(uuid.uuid4())   # unique member so we can remove it precisely

        try:
            pipe = self._r.pipeline()
            pipe.zremrangebyscore(key, 0, window_start)  # evict expired entries
            pipe.zadd(key, {member: now})                 # tentatively record request
            pipe.zcard(key)                               # count in current window
            pipe.expire(key, window + 1)                  # auto-cleanup
            results = pipe.execute()
            count = results[2]

            if count > limit:
                # Over limit — remove the entry we just added and report retry_after
                self._r.zrem(key, member)
                oldest = self._r.zrange(key, 0, 0, withscores=True)
                if oldest:
                    retry_after = int(oldest[0][1] + window - now) + 1
                else:
                    retry_after = window
                return False, max(1, retry_after)

            return True, 0

        except Exception as exc:
            logger.warning(
                "RateLimiter.check error (allowing request): %s", exc
            )
            return True, 0

    def reset(self, endpoint_class: str, identifier: str) -> None:
        """Clear rate limit bucket for a given identifier (useful in tests)."""
        if not self._available:
            return
        try:
            self._r.delete(f"rl:{endpoint_class}:{identifier}")
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Module-level singleton
# ---------------------------------------------------------------------------

_limiter: Optional[RateLimiter] = None


def get_limiter() -> RateLimiter:
    global _limiter
    if _limiter is None:
        _limiter = RateLimiter(
            os.environ.get("REDIS_URL", "redis://localhost:6379/0")
        )
    return _limiter


# ---------------------------------------------------------------------------
# FastAPI dependency factories
# ---------------------------------------------------------------------------

def ip_rate_limit(endpoint_class: str):
    """
    FastAPI dependency: rate-limit by client IP.

    Use for *unauthenticated* endpoints (login, register) where there is no
    user identity yet.  Returns a plain function (not async) — fine for sync deps.
    """
    def _dep(request: Request) -> None:
        if not _is_enabled():
            return
        limit, window = _load_limits().get(endpoint_class, (100, 60))
        identifier = RateLimiter.ip_id(request)
        allowed, retry_after = get_limiter().check(
            endpoint_class, identifier, limit, window
        )
        if not allowed:
            try:
                from observability.metrics import rate_limit_hits_total
                rate_limit_hits_total.labels(endpoint_class=endpoint_class, scope="ip").inc()
            except Exception:
                pass
            raise HTTPException(
                status_code=429,
                detail={
                    "error": "rate_limit_exceeded",
                    "message": (
                        f"Too many requests. "
                        f"Please try again in {retry_after} seconds."
                    ),
                    "retry_after": retry_after,
                },
                headers={"Retry-After": str(retry_after)},
            )

    return _dep


def user_rate_limit(endpoint_class: str):
    """
    FastAPI dependency: rate-limit by authenticated user email.

    Use for *authenticated* endpoints (ask, ingest, jobs).
    FastAPI caches get_current_user per-request, so there is no double-auth overhead.
    """
    # Local import avoids circular dependency at module load time.
    from auth import get_current_user as _gcu

    async def _dep(
        request: Request,
        current_user=Depends(_gcu),
    ) -> None:
        if not _is_enabled():
            return
        limit, window = _load_limits().get(endpoint_class, (100, 60))
        identifier = RateLimiter.user_id(current_user.email)
        allowed, retry_after = get_limiter().check(
            endpoint_class, identifier, limit, window
        )
        if not allowed:
            try:
                from observability.metrics import rate_limit_hits_total
                rate_limit_hits_total.labels(endpoint_class=endpoint_class, scope="user").inc()
            except Exception:
                pass
            raise HTTPException(
                status_code=429,
                detail={
                    "error": "rate_limit_exceeded",
                    "message": (
                        f"Too many requests. "
                        f"Please try again in {retry_after} seconds."
                    ),
                    "retry_after": retry_after,
                },
                headers={"Retry-After": str(retry_after)},
            )

    return _dep
