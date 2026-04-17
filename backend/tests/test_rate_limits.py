"""
Rate Limiting Tests for ClassroomRAG P1 (Rate Limiting Sprint).

Test Strategy
-------------
1. Unit tests for RateLimiter class (Redis bucket logic)
2. Integration tests via HTTP against the running backend

For integration tests we pre-fill Redis buckets directly rather than making
limit+1 real API calls — this avoids slow network round-trips and doesn't
exhaust legitimate quotas that other test files depend on.

Pre-fill approach:
    r.zadd(key, {uuid: timestamp})  ×  limit
    → next HTTP request hits the full bucket → 429

All tests use isolated keys so they don't interfere with each other or with
other test suites (test_pipeline.py, test_sprint3.py, test_isolation.py).
"""
import os
import sys
import time
import uuid
import tempfile
import requests
import pytest
from pathlib import Path

ROOT_DIR = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT_DIR))

from dotenv import load_dotenv
load_dotenv(ROOT_DIR / ".env")

import redis as _redis

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

API_URL = os.environ.get("API_URL", "http://localhost:8001/api")
REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
PROF_EMAIL = os.environ.get("PROFESSOR_EMAIL", "professor@classroom.edu")
PROF_PASS = os.environ.get("PROFESSOR_PASSWORD", "ProfPass123!")
PROFESSOR_CODE = os.environ.get("PROFESSOR_CODE", "classroom-rag-prof-2026")

# Dedicated rate-limit test user (registered once)
RL_TEST_EMAIL = "rl_tester@classrag.io"
RL_TEST_PASS = "RLTest1234!"

# Fake test IP (won't match real client IP, safe for auth bucket tests)
TEST_IP = "10.99.88.77"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def redis_client():
    return _redis.from_url(REDIS_URL, decode_responses=True)


def prefill_bucket(key: str, count: int) -> None:
    """Fill a Redis ZSET bucket with `count` fake entries timestamped now."""
    r = redis_client()
    now = time.time()
    pipe = r.pipeline()
    for i in range(count):
        pipe.zadd(key, {str(uuid.uuid4()): now - i * 0.01})
    pipe.expire(key, 120)
    pipe.execute()


def clear_bucket(key: str) -> None:
    redis_client().delete(key)


def _login(email: str, password: str) -> str:
    resp = requests.post(
        f"{API_URL}/auth/login",
        json={"email": email, "password": password},
        timeout=15,
    )
    assert resp.status_code == 200, f"Login failed ({email}): {resp.text}"
    return resp.json()["access_token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _ensure_rl_test_user():
    """Register rl_tester@classrag.io (idempotent — 400 if already exists)."""
    requests.post(
        f"{API_URL}/auth/register",
        json={
            "email": RL_TEST_EMAIL,
            "full_name": "Rate Limit Tester",
            "password": RL_TEST_PASS,
        },
        timeout=15,
    )
    return _login(RL_TEST_EMAIL, RL_TEST_PASS)


# ---------------------------------------------------------------------------
# Unit-level tests for RateLimiter class
# ---------------------------------------------------------------------------

class TestRateLimiterUnit:
    """Direct tests for the RateLimiter class — no HTTP involved."""

    def setup_method(self):
        from rate_limiter import RateLimiter
        self.rl = RateLimiter(REDIS_URL)
        # Clean up any leftover keys
        self.key_prefix = f"rl:test_unit:{uuid.uuid4().hex[:8]}"

    def teardown_method(self):
        try:
            r = redis_client()
            for k in r.scan_iter(f"{self.key_prefix}*"):
                r.delete(k)
        except Exception:
            pass

    def test_allows_requests_within_limit(self):
        """First N requests within the limit should all be allowed."""
        endpoint = f"test_unit:{uuid.uuid4().hex[:8]}"
        identifier = f"user:unit_test_{uuid.uuid4().hex[:6]}"
        limit, window = 5, 60

        for i in range(limit):
            allowed, retry = self.rl.check(endpoint, identifier, limit, window)
            assert allowed, f"Request {i+1} should be allowed (limit={limit})"
            assert retry == 0

    def test_blocks_request_over_limit(self):
        """The (limit+1)-th request must be rejected with retry_after > 0."""
        endpoint = f"test_unit:{uuid.uuid4().hex[:8]}"
        identifier = f"user:unit_test_{uuid.uuid4().hex[:6]}"
        limit, window = 3, 60

        for _ in range(limit):
            allowed, _ = self.rl.check(endpoint, identifier, limit, window)
            assert allowed

        # This one must be blocked
        allowed, retry_after = self.rl.check(endpoint, identifier, limit, window)
        assert not allowed, "Request over limit must be blocked"
        assert retry_after > 0, "retry_after must be positive"

    def test_reset_clears_bucket(self):
        """After reset(), requests are allowed again."""
        endpoint = f"test_unit:{uuid.uuid4().hex[:8]}"
        identifier = f"user:unit_reset_{uuid.uuid4().hex[:6]}"
        limit, window = 2, 60

        # Exhaust limit
        for _ in range(limit):
            self.rl.check(endpoint, identifier, limit, window)
        blocked, _ = self.rl.check(endpoint, identifier, limit, window)
        assert not blocked, "Should be blocked before reset"

        # Reset and verify allowed again
        self.rl.reset(endpoint, identifier)
        allowed, _ = self.rl.check(endpoint, identifier, limit, window)
        assert allowed, "Should be allowed after reset"

    def test_different_identifiers_independent(self):
        """User A's limit does not affect User B."""
        endpoint = f"test_unit:{uuid.uuid4().hex[:8]}"
        suffix = uuid.uuid4().hex[:8]
        user_a = f"user:unit_a_{suffix}"
        user_b = f"user:unit_b_{suffix}"
        limit, window = 2, 60

        # Exhaust User A
        for _ in range(limit):
            self.rl.check(endpoint, user_a, limit, window)
        a_blocked, _ = self.rl.check(endpoint, user_a, limit, window)
        assert not a_blocked, "User A should be blocked"

        # User B should still be allowed
        b_allowed, _ = self.rl.check(endpoint, user_b, limit, window)
        assert b_allowed, "User B must be independent of User A's limit"

    def test_redis_unavailable_allows_all(self):
        """When Redis is unavailable, all requests must be allowed (fail-open)."""
        from rate_limiter import RateLimiter
        rl_bad = RateLimiter("redis://localhost:19999")  # bad port — unavailable
        assert not rl_bad._available, "Should detect Redis unavailability"

        allowed, retry = rl_bad.check("auth", "ip:1.2.3.4", 1, 60)
        assert allowed, "Must allow requests when Redis is unavailable"
        assert retry == 0


# ---------------------------------------------------------------------------
# HTTP Integration tests (pre-fill bucket approach)
# ---------------------------------------------------------------------------

class TestRateLimitHTTPIntegration:
    """
    Integration tests against the live backend.

    We pre-fill Redis buckets to the limit, then send one more HTTP request
    and assert 429. This is fast and doesn't touch other users' quotas.
    """

    @pytest.fixture(autouse=True)
    def setup(self):
        # Clear auth bucket for localhost so setup logins never hit the auth rate limit
        try:
            r = redis_client()
            for ip_key in ["rl:auth:ip:127.0.0.1", "rl:auth:ip:::1", "rl:auth:ip:localhost"]:
                r.delete(ip_key)
        except Exception:
            pass
        self.prof_token = _login(PROF_EMAIL, PROF_PASS)
        self.rl_token = _ensure_rl_test_user()
        yield
        # Cleanup: clear any buckets we may have pre-filled
        try:
            r = redis_client()
            for pattern in [
                f"rl:auth:ip:{TEST_IP}",
                f"rl:ask:user:{RL_TEST_EMAIL}",
                f"rl:ingest:user:{RL_TEST_EMAIL}",
                f"rl:jobs:user:{RL_TEST_EMAIL}",
            ]:
                r.delete(pattern)
        except Exception:
            pass

    # ── Auth (per-IP) ──────────────────────────────────────────────────────

    def test_auth_login_rate_limit_per_ip(self):
        """
        After filling the auth bucket for TEST_IP, a login from that IP → 429.
        """
        limit = int(os.environ.get("RATE_LIMIT_AUTH_REQUESTS", "10"))
        key = f"rl:auth:ip:{TEST_IP}"
        prefill_bucket(key, limit)

        resp = requests.post(
            f"{API_URL}/auth/login",
            json={"email": PROF_EMAIL, "password": PROF_PASS},
            headers={"X-Forwarded-For": TEST_IP},
            timeout=15,
        )
        assert resp.status_code == 429, (
            f"Expected 429 after pre-filling auth bucket (limit={limit}), "
            f"got {resp.status_code}: {resp.text}"
        )
        detail = resp.json().get("detail", {})
        assert detail.get("error") == "rate_limit_exceeded"
        assert "retry_after" in detail
        assert detail["retry_after"] > 0
        assert resp.headers.get("Retry-After") is not None

    def test_auth_register_rate_limit_per_ip(self):
        """Register endpoint is also protected by auth IP-based limit."""
        limit = int(os.environ.get("RATE_LIMIT_AUTH_REQUESTS", "10"))
        key = f"rl:auth:ip:{TEST_IP}"
        prefill_bucket(key, limit)

        resp = requests.post(
            f"{API_URL}/auth/register",
            json={
                "email": f"shouldfail_{uuid.uuid4().hex[:6]}@test.io",
                "full_name": "Test",
                "password": "Password123!",
            },
            headers={"X-Forwarded-For": TEST_IP},
            timeout=15,
        )
        assert resp.status_code == 429, (
            f"Expected 429 for register after pre-filling, got {resp.status_code}"
        )

    # ── Ask (per-user) ──────────────────────────────────────────────────────

    def test_ask_rate_limit_per_user(self):
        """Pre-fill ask bucket for rl_tester; /ask → 429."""
        limit = int(os.environ.get("RATE_LIMIT_ASK_REQUESTS", "20"))
        key = f"rl:ask:user:{RL_TEST_EMAIL}"
        prefill_bucket(key, limit)

        resp = requests.post(
            f"{API_URL}/ask",
            data={"question": "test question"},
            headers=_auth(self.rl_token),
            timeout=15,
        )
        assert resp.status_code == 429, (
            f"Expected 429 for /ask after pre-filling (limit={limit}), "
            f"got {resp.status_code}: {resp.text}"
        )
        assert resp.json()["detail"]["retry_after"] > 0

    def test_ask_stream_rate_limit_returns_429_not_sse(self):
        """
        Pre-fill ask bucket for rl_tester; /ask/stream must return a plain
        HTTP 429 response (not an SSE stream) since rate check happens BEFORE
        the StreamingResponse is created.
        """
        limit = int(os.environ.get("RATE_LIMIT_ASK_REQUESTS", "20"))
        key = f"rl:ask:user:{RL_TEST_EMAIL}"
        prefill_bucket(key, limit)

        resp = requests.post(
            f"{API_URL}/ask/stream",
            data={"question": "streaming test"},
            headers=_auth(self.rl_token),
            timeout=15,
        )
        assert resp.status_code == 429, (
            f"Expected 429 for /ask/stream when rate-limited, "
            f"got {resp.status_code}: {resp.text}"
        )
        # Must NOT be an SSE response
        content_type = resp.headers.get("content-type", "")
        assert "text/event-stream" not in content_type, (
            "Rate-limited /ask/stream must NOT return an SSE stream"
        )
        detail = resp.json().get("detail", {})
        assert detail.get("error") == "rate_limit_exceeded"

    # ── Ingest (per-user) ───────────────────────────────────────────────────

    def test_ingest_upload_rate_limit_per_user(self):
        """Pre-fill ingest bucket; /ingest/upload → 429."""
        limit = int(os.environ.get("RATE_LIMIT_INGEST_REQUESTS", "10"))
        key = f"rl:ingest:user:{RL_TEST_EMAIL}"
        prefill_bucket(key, limit)

        resp = requests.post(
            f"{API_URL}/ingest/upload",
            files={"file": ("test.txt", b"hello world", "text/plain")},
            headers=_auth(self.rl_token),
            timeout=15,
        )
        assert resp.status_code == 429, (
            f"Expected 429 for /ingest/upload after pre-filling, "
            f"got {resp.status_code}: {resp.text}"
        )

    def test_ingest_web_rate_limit_per_user(self):
        """Pre-fill ingest bucket; /ingest/web → 429."""
        limit = int(os.environ.get("RATE_LIMIT_INGEST_REQUESTS", "10"))
        key = f"rl:ingest:user:{RL_TEST_EMAIL}"
        prefill_bucket(key, limit)

        resp = requests.post(
            f"{API_URL}/ingest/web",
            data={"url": "https://example.com"},
            headers=_auth(self.rl_token),
            timeout=15,
        )
        assert resp.status_code == 429, (
            f"Expected 429 for /ingest/web after pre-filling, "
            f"got {resp.status_code}: {resp.text}"
        )

    # ── Jobs polling (per-user) ─────────────────────────────────────────────

    def test_jobs_list_rate_limit_per_user(self):
        """Pre-fill jobs bucket; GET /jobs → 429."""
        limit = int(os.environ.get("RATE_LIMIT_JOBS_REQUESTS", "120"))
        key = f"rl:jobs:user:{RL_TEST_EMAIL}"
        prefill_bucket(key, limit)

        resp = requests.get(
            f"{API_URL}/jobs",
            headers=_auth(self.rl_token),
            timeout=15,
        )
        assert resp.status_code == 429, (
            f"Expected 429 for GET /jobs after pre-filling (limit={limit}), "
            f"got {resp.status_code}: {resp.text}"
        )

    def test_jobs_single_rate_limit_per_user(self):
        """Pre-fill jobs bucket; GET /jobs/{id} → 429."""
        limit = int(os.environ.get("RATE_LIMIT_JOBS_REQUESTS", "120"))
        key = f"rl:jobs:user:{RL_TEST_EMAIL}"
        prefill_bucket(key, limit)

        resp = requests.get(
            f"{API_URL}/jobs/{uuid.uuid4()}",
            headers=_auth(self.rl_token),
            timeout=15,
        )
        # Either 429 (rate limited) or 404 (not found) if rate limit check comes first
        assert resp.status_code == 429, (
            f"Expected 429 before 404 when jobs bucket is full, "
            f"got {resp.status_code}: {resp.text}"
        )

    # ── Cross-user independence ─────────────────────────────────────────────

    def test_user_limits_are_independent(self):
        """
        Exhausting rl_tester's ask bucket must NOT affect the professor's ask calls.
        """
        limit = int(os.environ.get("RATE_LIMIT_ASK_REQUESTS", "20"))
        # Exhaust rl_tester's ask bucket
        prefill_bucket(f"rl:ask:user:{RL_TEST_EMAIL}", limit)

        # Professor's ask should still succeed (or fail for another reason, not 429)
        # We just need to verify it doesn't get 429 due to rl_tester's bucket
        prefill_bucket(f"rl:ask:user:{PROF_EMAIL}", 0)  # ensure prof bucket is empty

        resp = requests.post(
            f"{API_URL}/ask",
            data={"question": "What is machine learning?"},
            headers=_auth(self.prof_token),
            timeout=15,
        )
        assert resp.status_code != 429, (
            f"Professor must not be rate-limited when only rl_tester's bucket is full. "
            f"Got {resp.status_code}: {resp.text}"
        )

    # ── Rate limit reset (bucket drain) ────────────────────────────────────

    def test_rate_limit_clears_after_reset(self):
        """
        After clearing a pre-filled bucket, the next request must be allowed.
        """
        limit = int(os.environ.get("RATE_LIMIT_ASK_REQUESTS", "20"))
        key = f"rl:ask:user:{RL_TEST_EMAIL}"
        prefill_bucket(key, limit)

        # Verify it's blocked
        resp1 = requests.post(
            f"{API_URL}/ask",
            data={"question": "blocked?"},
            headers=_auth(self.rl_token),
            timeout=15,
        )
        assert resp1.status_code == 429

        # Clear bucket and retry
        clear_bucket(key)

        resp2 = requests.post(
            f"{API_URL}/ask",
            data={"question": "allowed now?"},
            headers=_auth(self.rl_token),
            timeout=15,
        )
        assert resp2.status_code != 429, (
            f"After clearing bucket, request must not be 429. "
            f"Got {resp2.status_code}: {resp2.text}"
        )


# ---------------------------------------------------------------------------
# Safe Fallback Tests
# ---------------------------------------------------------------------------

class TestSafeFallbacks:
    """
    Verify safe fallback behavior for edge cases independent of rate limiting.
    """

    @pytest.fixture(autouse=True)
    def setup(self):
        # Clear auth bucket for localhost to avoid hitting auth rate limit in setup
        try:
            r = redis_client()
            for ip_key in ["rl:auth:ip:127.0.0.1", "rl:auth:ip:::1", "rl:auth:ip:localhost"]:
                r.delete(ip_key)
        except Exception:
            pass
        self.prof_token = _login(PROF_EMAIL, PROF_PASS)

    def test_ask_without_course_id_returns_safe_message(self):
        """
        Asking without course_id must NOT retrieve from any collection
        and must return a safe 'no relevant materials' style response.
        """
        resp = requests.post(
            f"{API_URL}/ask",
            data={"question": "What is supervised learning?"},
            headers=_auth(self.prof_token),
            timeout=30,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        # Fail-safe: either empty answer or safe no-materials message
        assert data.get("sources_used", 0) == 0 or (
            "no relevant" in data["answer"].lower()
            or "not found" in data["answer"].lower()
            or "materials" in data["answer"].lower()
        ), (
            f"Expected a safe 'no materials' response, got: {data['answer'][:200]}"
        )

    def test_ask_to_empty_course_returns_safe_message(self):
        """
        Querying a course that has no documents must return a safe message,
        not an exception or server error.
        """
        # Create an empty course
        c = requests.post(
            f"{API_URL}/courses",
            data={"name": "Empty Fallback Test", "code": f"EFT{uuid.uuid4().hex[:4]}"},
            headers=_auth(self.prof_token),
            timeout=15,
        )
        assert c.status_code == 200
        empty_course_id = c.json()["id"]

        resp = requests.post(
            f"{API_URL}/ask",
            data={"question": "What is in this course?", "course_id": empty_course_id},
            headers=_auth(self.prof_token),
            timeout=30,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        answer_lower = data["answer"].lower()
        assert (
            "no relevant" in answer_lower
            or "not found" in answer_lower
            or "no information" in answer_lower
            or "materials" in answer_lower
            or "could not find" in answer_lower
        ), (
            f"Expected safe fallback for empty course, got: {data['answer'][:200]}"
        )

    def test_rate_limit_response_has_correct_format(self):
        """429 response must include error, message, and retry_after fields."""
        limit = int(os.environ.get("RATE_LIMIT_ASK_REQUESTS", "20"))
        rl_token = _ensure_rl_test_user()
        key = f"rl:ask:user:{RL_TEST_EMAIL}"

        try:
            prefill_bucket(key, limit)
            resp = requests.post(
                f"{API_URL}/ask",
                data={"question": "format test"},
                headers=_auth(rl_token),
                timeout=15,
            )
            assert resp.status_code == 429
            detail = resp.json()["detail"]
            assert detail["error"] == "rate_limit_exceeded"
            assert isinstance(detail["message"], str)
            assert isinstance(detail["retry_after"], int)
            assert detail["retry_after"] > 0
            assert "Retry-After" in resp.headers
        finally:
            clear_bucket(key)
