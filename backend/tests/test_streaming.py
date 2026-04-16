"""
Backend API tests for ClassroomRAG - SSE streaming and non-streaming endpoints.

Updated for Sprint 2: all protected endpoints now require a Bearer token.
The student_token fixture logs in once and injects the Authorization header.

Covers:
  - GET /api/health
  - POST /api/auth/login
  - GET /api/auth/me  (new: validates real JWT)
  - POST /api/ask (non-streaming, JWT-protected)
  - POST /api/ask/stream (SSE streaming, JWT-protected)
"""

import os
import json
import pytest
import requests
import time

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')

TEST_EMAIL = "testuser@classrag.io"
TEST_PASSWORD = "Test1234!"


# ─── fixtures ────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def api_client():
    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})
    return session


@pytest.fixture(scope="module")
def student_token(api_client):
    response = api_client.post(f"{BASE_URL}/api/auth/login", json={
        "email": TEST_EMAIL,
        "password": TEST_PASSWORD,
    })
    if response.status_code == 200:
        return response.json().get("access_token")
    pytest.skip(f"Authentication failed ({response.status_code}): {response.text}")


@pytest.fixture(scope="module")
def auth_headers(student_token):
    """Returns headers dict with Bearer token for authenticated requests."""
    return {"Authorization": f"Bearer {student_token}"}


# ─── health check ─────────────────────────────────────────────────────────────

class TestHealth:
    """Health check endpoint (public)"""

    def test_health_returns_200(self, api_client):
        response = api_client.get(f"{BASE_URL}/api/health")
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"

    def test_health_returns_healthy_status(self, api_client):
        response = api_client.get(f"{BASE_URL}/api/health")
        assert response.status_code == 200
        data = response.json()
        assert data.get("status") == "healthy", f"Expected 'healthy', got: {data}"


# ─── auth tests ───────────────────────────────────────────────────────────────

class TestAuth:
    """Authentication endpoints"""

    def test_login_success(self, api_client):
        response = api_client.post(f"{BASE_URL}/api/auth/login", json={
            "email": TEST_EMAIL,
            "password": TEST_PASSWORD,
        })
        assert response.status_code == 200, f"Login failed ({response.status_code}): {response.text}"

    def test_login_returns_access_token(self, api_client):
        response = api_client.post(f"{BASE_URL}/api/auth/login", json={
            "email": TEST_EMAIL, "password": TEST_PASSWORD,
        })
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert len(data["access_token"]) > 10

    def test_login_returns_user_object(self, api_client):
        response = api_client.post(f"{BASE_URL}/api/auth/login", json={
            "email": TEST_EMAIL, "password": TEST_PASSWORD,
        })
        assert response.status_code == 200
        user = response.json().get("user", {})
        assert user.get("email") == TEST_EMAIL
        assert "role" in user

    def test_login_invalid_credentials_returns_401(self, api_client):
        response = api_client.post(f"{BASE_URL}/api/auth/login", json={
            "email": "wrong@example.com", "password": "WrongPassword",
        })
        assert response.status_code == 401

    def test_get_me_requires_auth(self, api_client):
        """GET /api/auth/me without token → 403 (missing Bearer)."""
        response = api_client.get(f"{BASE_URL}/api/auth/me")
        assert response.status_code in (401, 403), \
            f"Expected 401/403, got {response.status_code}"

    def test_get_me_with_valid_token(self, api_client, auth_headers):
        """GET /api/auth/me with valid token returns the correct user."""
        response = api_client.get(
            f"{BASE_URL}/api/auth/me",
            headers={**api_client.headers, **auth_headers},
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        data = response.json()
        assert data.get("email") == TEST_EMAIL


# ─── non-streaming ask endpoint ───────────────────────────────────────────────

class TestAskNonStreaming:
    """POST /api/ask — now requires Bearer token"""

    def test_ask_without_token_returns_403(self, api_client):
        """No auth → 403."""
        response = api_client.post(
            f"{BASE_URL}/api/ask",
            data={"question": "What is X?"},
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=10,
        )
        assert response.status_code in (401, 403), \
            f"Expected 401/403, got {response.status_code}"

    def test_ask_returns_200(self, api_client, auth_headers):
        response = api_client.post(
            f"{BASE_URL}/api/ask",
            data={"question": "What is this course about?"},
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                **auth_headers,
            },
            timeout=60,
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"

    def test_ask_returns_answer_and_citations(self, api_client, auth_headers):
        response = api_client.post(
            f"{BASE_URL}/api/ask",
            data={"question": "What topics are covered?"},
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                **auth_headers,
            },
            timeout=60,
        )
        assert response.status_code == 200
        data = response.json()
        assert "answer" in data and len(data["answer"]) > 0
        assert "citations" in data and isinstance(data["citations"], list)


# ─── SSE streaming ask endpoint ───────────────────────────────────────────────

class TestAskStream:
    """POST /api/ask/stream — JWT-protected SSE endpoint"""

    def _collect_sse_events(self, response) -> list:
        events = []
        buffer = ""
        for chunk in response.iter_content(chunk_size=None):
            buffer += chunk.decode("utf-8", errors="replace")
            parts = buffer.split("\n\n")
            buffer = parts.pop()
            for part in parts:
                for line in part.strip().splitlines():
                    if line.startswith("data: "):
                        raw = line[6:].strip()
                        if raw:
                            try:
                                events.append(json.loads(raw))
                            except json.JSONDecodeError:
                                pass
        return events

    def test_stream_without_token_returns_403(self, api_client):
        """No auth → 403."""
        response = api_client.post(
            f"{BASE_URL}/api/ask/stream",
            data={"question": "What is X?"},
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            stream=True,
            timeout=10,
        )
        assert response.status_code in (401, 403), \
            f"Expected 401/403, got {response.status_code}"
        response.close()

    def test_stream_returns_200(self, api_client, auth_headers):
        response = api_client.post(
            f"{BASE_URL}/api/ask/stream",
            data={"question": "What is this course about?"},
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                **auth_headers,
            },
            stream=True,
            timeout=90,
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text[:500]}"

    def test_stream_content_type_is_event_stream(self, api_client, auth_headers):
        response = api_client.post(
            f"{BASE_URL}/api/ask/stream",
            data={"question": "What is this course about?"},
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                **auth_headers,
            },
            stream=True,
            timeout=90,
        )
        assert response.status_code == 200
        assert "text/event-stream" in response.headers.get("content-type", "")
        response.close()

    def test_stream_emits_delta_events(self, api_client, auth_headers):
        response = api_client.post(
            f"{BASE_URL}/api/ask/stream",
            data={"question": "What is this course about?"},
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                **auth_headers,
            },
            stream=True,
            timeout=90,
        )
        assert response.status_code == 200
        events = self._collect_sse_events(response)
        delta_events = [e for e in events if "delta" in e]
        assert len(delta_events) > 0, f"Expected at least one delta event. Events: {events}"

    def test_stream_ends_with_done_event(self, api_client, auth_headers):
        response = api_client.post(
            f"{BASE_URL}/api/ask/stream",
            data={"question": "What is this course about?"},
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                **auth_headers,
            },
            stream=True,
            timeout=90,
        )
        assert response.status_code == 200
        events = self._collect_sse_events(response)
        done_events = [e for e in events if e.get("done") is True]
        assert len(done_events) > 0, f"No 'done' event found. Events: {events}"

    def test_stream_done_event_has_citations(self, api_client, auth_headers):
        response = api_client.post(
            f"{BASE_URL}/api/ask/stream",
            data={"question": "What is this course about?"},
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                **auth_headers,
            },
            stream=True,
            timeout=90,
        )
        assert response.status_code == 200
        events = self._collect_sse_events(response)
        done_event = next((e for e in events if e.get("done")), None)
        assert done_event is not None
        assert "citations" in done_event
        assert isinstance(done_event["citations"], list)

    def test_stream_full_answer_assembled_from_deltas(self, api_client, auth_headers):
        response = api_client.post(
            f"{BASE_URL}/api/ask/stream",
            data={"question": "What is this course about?"},
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                **auth_headers,
            },
            stream=True,
            timeout=90,
        )
        assert response.status_code == 200
        events = self._collect_sse_events(response)
        assembled = "".join(e.get("delta", "") for e in events if "delta" in e)
        assert len(assembled) > 10, f"Assembled answer too short: '{assembled}'"
