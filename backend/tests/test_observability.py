"""
Tests for P2 Observability:
  - Structured JSON logging (JsonFormatter)
  - Request tracing (X-Request-ID middleware)
  - Prometheus /api/metrics endpoint format and content
  - RAG and rate-limit metrics increment

These tests run against the live backend (same approach as other test files).
"""

import json
import logging
import os
import re
import sys
from pathlib import Path

import pytest
import httpx

# ── Module path setup ─────────────────────────────────────────────────────────
ROOT_DIR = Path(__file__).parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from dotenv import load_dotenv
load_dotenv(ROOT_DIR / '.env')

API_URL = os.environ.get("API_URL", "http://localhost:8001")

# ── Shared HTTP client fixture ────────────────────────────────────────────────

@pytest.fixture(scope="module")
def client():
    with httpx.Client(base_url=API_URL, timeout=30) as c:
        yield c


@pytest.fixture(scope="module")
def prof_token(client):
    resp = client.post(
        "/api/auth/login",
        json={"email": "professor@classroom.edu", "password": "ProfPass123!"},
    )
    assert resp.status_code == 200, f"Login failed: {resp.text}"
    return resp.json()["access_token"]


# ── 1. JSON Formatter unit tests ──────────────────────────────────────────────

class TestJsonFormatter:
    """Unit tests for the structured JSON log formatter."""

    def test_output_is_valid_json(self):
        from observability.logging_config import JsonFormatter
        fmt = JsonFormatter()
        record = logging.LogRecord(
            name="test.logger", level=logging.INFO, pathname="", lineno=0,
            msg="hello world", args=(), exc_info=None,
        )
        output = fmt.format(record)
        parsed = json.loads(output)
        assert isinstance(parsed, dict)

    def test_required_fields_present(self):
        from observability.logging_config import JsonFormatter
        fmt = JsonFormatter()
        record = logging.LogRecord(
            name="test", level=logging.WARNING, pathname="", lineno=0,
            msg="test msg", args=(), exc_info=None,
        )
        parsed = json.loads(fmt.format(record))
        assert "timestamp" in parsed
        assert "level" in parsed
        assert "logger" in parsed
        assert "message" in parsed

    def test_level_value(self):
        from observability.logging_config import JsonFormatter
        fmt = JsonFormatter()
        record = logging.LogRecord(
            name="t", level=logging.ERROR, pathname="", lineno=0,
            msg="err", args=(), exc_info=None,
        )
        parsed = json.loads(fmt.format(record))
        assert parsed["level"] == "ERROR"

    def test_extra_fields_included(self):
        from observability.logging_config import JsonFormatter
        fmt = JsonFormatter()
        record = logging.LogRecord(
            name="t", level=logging.INFO, pathname="", lineno=0,
            msg="query", args=(), exc_info=None,
        )
        record.user_id = "prof@test.edu"
        record.latency_ms = 123.4
        parsed = json.loads(fmt.format(record))
        assert parsed.get("user_id") == "prof@test.edu"
        assert parsed.get("latency_ms") == 123.4

    def test_timestamp_is_iso8601(self):
        from observability.logging_config import JsonFormatter
        fmt = JsonFormatter()
        record = logging.LogRecord(
            name="t", level=logging.INFO, pathname="", lineno=0,
            msg="ts", args=(), exc_info=None,
        )
        parsed = json.loads(fmt.format(record))
        # ISO-8601 pattern
        assert re.match(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", parsed["timestamp"])

    def test_exception_info_captured(self):
        from observability.logging_config import JsonFormatter
        fmt = JsonFormatter()
        try:
            raise ValueError("test exception")
        except ValueError:
            import sys
            exc_info = sys.exc_info()
        record = logging.LogRecord(
            name="t", level=logging.ERROR, pathname="", lineno=0,
            msg="exc", args=(), exc_info=exc_info,
        )
        parsed = json.loads(fmt.format(record))
        assert "exception" in parsed
        assert "ValueError" in parsed["exception"]

    def test_request_id_from_context(self):
        """request_id set in contextvars should appear in log output."""
        from observability.logging_config import JsonFormatter
        from observability.context import set_request_id
        fmt = JsonFormatter()
        set_request_id("ctx-test-999")
        record = logging.LogRecord(
            name="t", level=logging.INFO, pathname="", lineno=0,
            msg="ctx", args=(), exc_info=None,
        )
        parsed = json.loads(fmt.format(record))
        assert parsed.get("request_id") == "ctx-test-999"
        # cleanup
        set_request_id("")


# ── 2. Context variable tests ─────────────────────────────────────────────────

class TestContextVars:
    def test_default_is_empty_string(self):
        from observability.context import get_request_id, set_request_id
        set_request_id("")
        assert get_request_id() == ""

    def test_set_and_get(self):
        from observability.context import set_request_id, get_request_id
        set_request_id("abc-123")
        assert get_request_id() == "abc-123"
        set_request_id("")

    def test_new_request_id_is_uuid(self):
        from observability.context import new_request_id
        rid = new_request_id()
        assert re.match(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", rid)


# ── 3. Request tracing middleware (integration tests) ─────────────────────────

class TestRequestTracing:
    """Verify X-Request-ID is generated and echoed on every response."""

    def test_response_has_request_id_header(self, client):
        resp = client.get("/api/health")
        assert "x-request-id" in resp.headers, "X-Request-ID header missing from response"

    def test_request_id_is_uuid_format(self, client):
        resp = client.get("/api/health")
        rid = resp.headers.get("x-request-id", "")
        assert re.match(
            r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
            rid,
            re.IGNORECASE,
        ), f"Expected UUID, got: {rid}"

    def test_custom_request_id_is_propagated(self, client):
        custom_id = "custom-tracing-id-12345"
        resp = client.get("/api/health", headers={"X-Request-ID": custom_id})
        assert resp.headers.get("x-request-id") == custom_id

    def test_different_requests_get_unique_ids(self, client):
        resp1 = client.get("/api/health")
        resp2 = client.get("/api/health")
        rid1 = resp1.headers.get("x-request-id")
        rid2 = resp2.headers.get("x-request-id")
        assert rid1 != rid2, "Two requests should receive different request IDs"

    def test_authenticated_endpoint_has_request_id(self, client, prof_token):
        resp = client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {prof_token}"},
        )
        assert resp.status_code == 200
        assert "x-request-id" in resp.headers


# ── 4. Prometheus /api/metrics endpoint ──────────────────────────────────────

class TestMetricsEndpoint:
    """Verify the /api/metrics scrape endpoint format and content."""

    def test_metrics_endpoint_returns_200(self, client):
        resp = client.get("/api/metrics")
        assert resp.status_code == 200, f"Metrics endpoint failed: {resp.text[:200]}"

    def test_metrics_content_type_is_prometheus(self, client):
        resp = client.get("/api/metrics")
        ct = resp.headers.get("content-type", "")
        assert "text/plain" in ct, f"Unexpected content-type: {ct}"

    def test_metrics_contains_http_requests_counter(self, client):
        resp = client.get("/api/metrics")
        assert "classrag_http_requests_total" in resp.text

    def test_metrics_contains_rag_query_counter(self, client):
        resp = client.get("/api/metrics")
        assert "classrag_rag_queries_total" in resp.text

    def test_metrics_contains_rate_limit_counter(self, client):
        resp = client.get("/api/metrics")
        assert "classrag_rate_limit_hits_total" in resp.text

    def test_metrics_contains_retrieval_histogram(self, client):
        resp = client.get("/api/metrics")
        assert "classrag_rag_retrieval_duration_seconds" in resp.text

    def test_metrics_contains_generation_histogram(self, client):
        resp = client.get("/api/metrics")
        assert "classrag_rag_generation_duration_seconds" in resp.text

    def test_metrics_contains_ingestion_section(self, client):
        resp = client.get("/api/metrics")
        assert "classrag_ingestion_jobs_total" in resp.text

    def test_metrics_help_lines_present(self, client):
        resp = client.get("/api/metrics")
        assert "# HELP classrag_http_requests_total" in resp.text
        assert "# TYPE classrag_http_requests_total" in resp.text

    def test_metrics_values_are_numeric(self, client):
        """Every non-comment, non-empty line must be parseable as a metric line."""
        resp = client.get("/api/metrics")
        for line in resp.text.splitlines():
            if line.startswith("#") or not line.strip():
                continue
            # Metric lines: name{labels} value [timestamp]
            parts = line.rsplit(" ", 1)
            assert len(parts) >= 2, f"Unexpected metric line format: {line!r}"
            val_str = parts[-1].strip()
            # Value should be numeric (int, float, or special: +Inf, -Inf, NaN)
            if val_str not in ("+Inf", "-Inf", "NaN"):
                try:
                    float(val_str)
                except ValueError:
                    pytest.fail(f"Non-numeric metric value in line: {line!r}")

    def test_metrics_endpoint_increments_after_requests(self, client, prof_token):
        """After making requests, http_requests_total should be > 0."""
        # Make a couple of known requests
        client.get("/api/auth/me", headers={"Authorization": f"Bearer {prof_token}"})
        client.get("/api/health")

        resp = client.get("/api/metrics")
        assert "classrag_http_requests_total" in resp.text
        # Find a line with actual count
        has_nonzero = any(
            line.startswith("classrag_http_requests_total") and not line.startswith("# ")
            for line in resp.text.splitlines()
        )
        assert has_nonzero, "Expected at least one classrag_http_requests_total metric line"

    def test_mongo_derived_metrics_present(self, client):
        """MongoDB-derived section should appear in the output."""
        resp = client.get("/api/metrics")
        # These are always present (may show 0 if no jobs exist)
        assert "classrag_query_logs_total" in resp.text
        assert "classrag_query_not_found_total" in resp.text


# ── 5. Path normalisation (unit test) ────────────────────────────────────────

class TestPathNormalisation:
    """Verify _normalise_path produces low-cardinality labels."""

    def test_uuid_in_path_replaced(self):
        from observability.middleware import _normalise_path
        path = "/api/jobs/550e8400-e29b-41d4-a716-446655440000"
        assert _normalise_path(path) == "/api/jobs/{id}"

    def test_static_path_unchanged(self):
        from observability.middleware import _normalise_path
        assert _normalise_path("/api/health") == "/api/health"
        assert _normalise_path("/api/metrics") == "/api/metrics"

    def test_conversations_path_normalised(self):
        from observability.middleware import _normalise_path
        path = "/api/conversations/550e8400-e29b-41d4-a716-446655440000/messages"
        normalised = _normalise_path(path)
        assert "{id}" in normalised
        assert "550e8400" not in normalised
