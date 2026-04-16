"""
Backend API tests for ClassroomRAG - SSE streaming and non-streaming endpoints.
Covers:
  - GET /api/health
  - POST /api/auth/login
  - POST /api/ask (non-streaming)
  - POST /api/ask/stream (SSE streaming)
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
def student_user(api_client):
    response = api_client.post(f"{BASE_URL}/api/auth/login", json={
        "email": TEST_EMAIL,
        "password": TEST_PASSWORD,
    })
    if response.status_code == 200:
        return response.json().get("user")
    pytest.skip(f"Authentication failed: {response.text}")


# ─── health check ─────────────────────────────────────────────────────────────

class TestHealth:
    """Health check endpoint"""

    def test_health_returns_200(self, api_client):
        response = api_client.get(f"{BASE_URL}/api/health")
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"

    def test_health_returns_healthy_status(self, api_client):
        response = api_client.get(f"{BASE_URL}/api/health")
        assert response.status_code == 200
        data = response.json()
        assert "status" in data, f"Missing 'status' in response: {data}"
        assert data["status"] == "healthy", f"Expected 'healthy', got '{data['status']}'"


# ─── auth tests ───────────────────────────────────────────────────────────────

class TestAuth:
    """Authentication endpoint tests"""

    def test_login_success(self, api_client):
        response = api_client.post(f"{BASE_URL}/api/auth/login", json={
            "email": TEST_EMAIL,
            "password": TEST_PASSWORD,
        })
        assert response.status_code == 200, f"Login failed ({response.status_code}): {response.text}"

    def test_login_returns_access_token(self, api_client):
        response = api_client.post(f"{BASE_URL}/api/auth/login", json={
            "email": TEST_EMAIL,
            "password": TEST_PASSWORD,
        })
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data, f"No 'access_token' in response: {data}"
        assert isinstance(data["access_token"], str) and len(data["access_token"]) > 10

    def test_login_returns_user_object(self, api_client):
        response = api_client.post(f"{BASE_URL}/api/auth/login", json={
            "email": TEST_EMAIL,
            "password": TEST_PASSWORD,
        })
        assert response.status_code == 200
        data = response.json()
        assert "user" in data, f"No 'user' in response: {data}"
        user = data["user"]
        assert user["email"] == TEST_EMAIL
        assert "role" in user
        assert "full_name" in user

    def test_login_invalid_credentials_returns_401(self, api_client):
        response = api_client.post(f"{BASE_URL}/api/auth/login", json={
            "email": "wrong@example.com",
            "password": "WrongPassword123",
        })
        assert response.status_code == 401, f"Expected 401, got {response.status_code}: {response.text}"


# ─── non-streaming ask endpoint ───────────────────────────────────────────────

class TestAskNonStreaming:
    """POST /api/ask - non-streaming endpoint"""

    def test_ask_returns_200(self, api_client, student_user):
        response = api_client.post(
            f"{BASE_URL}/api/ask",
            data={
                "question": "What is this course about?",
                "user_email": student_user["email"],
                "user_role": student_user.get("role", "student"),
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=60,
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"

    def test_ask_returns_answer_field(self, api_client, student_user):
        response = api_client.post(
            f"{BASE_URL}/api/ask",
            data={
                "question": "What topics are covered in the course materials?",
                "user_email": student_user["email"],
                "user_role": student_user.get("role", "student"),
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=60,
        )
        assert response.status_code == 200
        data = response.json()
        assert "answer" in data, f"No 'answer' field in response: {data}"
        assert isinstance(data["answer"], str) and len(data["answer"]) > 0

    def test_ask_returns_citations_field(self, api_client, student_user):
        response = api_client.post(
            f"{BASE_URL}/api/ask",
            data={
                "question": "Describe the main concepts.",
                "user_email": student_user["email"],
                "user_role": student_user.get("role", "student"),
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=60,
        )
        assert response.status_code == 200
        data = response.json()
        assert "citations" in data, f"No 'citations' field in response: {data}"
        assert isinstance(data["citations"], list), f"Expected list for citations, got: {type(data['citations'])}"


# ─── SSE streaming ask endpoint ───────────────────────────────────────────────

class TestAskStream:
    """POST /api/ask/stream - SSE streaming endpoint"""

    def _collect_sse_events(self, response) -> list:
        """Parse SSE response body and return list of parsed event dicts."""
        events = []
        buffer = ""
        for chunk in response.iter_content(chunk_size=None):
            buffer += chunk.decode("utf-8", errors="replace")
            # Split on double-newlines (SSE event delimiter)
            parts = buffer.split("\n\n")
            buffer = parts.pop()  # Last element may be incomplete
            for part in parts:
                part = part.strip()
                if not part:
                    continue
                for line in part.splitlines():
                    if line.startswith("data: "):
                        raw = line[6:].strip()
                        if raw:
                            try:
                                events.append(json.loads(raw))
                            except json.JSONDecodeError:
                                pass
        return events

    def test_stream_returns_200(self, api_client, student_user):
        response = api_client.post(
            f"{BASE_URL}/api/ask/stream",
            data={
                "question": "What is this course about?",
                "user_email": student_user["email"],
                "user_role": student_user.get("role", "student"),
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            stream=True,
            timeout=90,
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text[:500]}"

    def test_stream_content_type_is_event_stream(self, api_client, student_user):
        response = api_client.post(
            f"{BASE_URL}/api/ask/stream",
            data={
                "question": "What is this course about?",
                "user_email": student_user["email"],
                "user_role": student_user.get("role", "student"),
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            stream=True,
            timeout=90,
        )
        assert response.status_code == 200
        content_type = response.headers.get("content-type", "")
        assert "text/event-stream" in content_type, f"Expected text/event-stream, got: {content_type}"
        response.close()

    def test_stream_emits_delta_events(self, api_client, student_user):
        """Verify that at least one 'delta' event is received."""
        response = api_client.post(
            f"{BASE_URL}/api/ask/stream",
            data={
                "question": "What is this course about?",
                "user_email": student_user["email"],
                "user_role": student_user.get("role", "student"),
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            stream=True,
            timeout=90,
        )
        assert response.status_code == 200
        events = self._collect_sse_events(response)
        delta_events = [e for e in events if "delta" in e]
        assert len(delta_events) > 0, f"Expected at least one delta event. Events received: {events}"

    def test_stream_ends_with_done_event(self, api_client, student_user):
        """Verify that the final event has 'done': true."""
        response = api_client.post(
            f"{BASE_URL}/api/ask/stream",
            data={
                "question": "What is this course about?",
                "user_email": student_user["email"],
                "user_role": student_user.get("role", "student"),
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            stream=True,
            timeout=90,
        )
        assert response.status_code == 200
        events = self._collect_sse_events(response)
        done_events = [e for e in events if e.get("done") is True]
        assert len(done_events) > 0, f"No 'done' event found. Events: {events}"

    def test_stream_done_event_has_citations(self, api_client, student_user):
        """The 'done' event must have a 'citations' array."""
        response = api_client.post(
            f"{BASE_URL}/api/ask/stream",
            data={
                "question": "What is this course about?",
                "user_email": student_user["email"],
                "user_role": student_user.get("role", "student"),
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            stream=True,
            timeout=90,
        )
        assert response.status_code == 200
        events = self._collect_sse_events(response)
        done_events = [e for e in events if e.get("done") is True]
        assert len(done_events) > 0, f"No 'done' event found. Events: {events}"
        done_event = done_events[-1]
        assert "citations" in done_event, f"No 'citations' in done event: {done_event}"
        assert isinstance(done_event["citations"], list), \
            f"Expected citations to be a list, got: {type(done_event['citations'])}"

    def test_stream_delta_events_contain_text(self, api_client, student_user):
        """Delta events must carry non-empty string text."""
        response = api_client.post(
            f"{BASE_URL}/api/ask/stream",
            data={
                "question": "What is this course about?",
                "user_email": student_user["email"],
                "user_role": student_user.get("role", "student"),
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            stream=True,
            timeout=90,
        )
        assert response.status_code == 200
        events = self._collect_sse_events(response)
        delta_events = [e for e in events if "delta" in e]
        assert len(delta_events) > 0, "No delta events received"
        # At least some delta events should have non-empty text
        non_empty = [e for e in delta_events if e["delta"]]
        assert len(non_empty) > 0, f"All delta events are empty: {delta_events}"

    def test_stream_full_answer_assembled_from_deltas(self, api_client, student_user):
        """Assembled answer from deltas must be non-empty."""
        response = api_client.post(
            f"{BASE_URL}/api/ask/stream",
            data={
                "question": "What is this course about?",
                "user_email": student_user["email"],
                "user_role": student_user.get("role", "student"),
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            stream=True,
            timeout=90,
        )
        assert response.status_code == 200
        events = self._collect_sse_events(response)
        assembled = "".join(e.get("delta", "") for e in events if "delta" in e)
        assert len(assembled) > 10, f"Assembled answer too short: '{assembled}'"

    def test_stream_event_ordering(self, api_client, student_user):
        """Delta events should come before the done event."""
        response = api_client.post(
            f"{BASE_URL}/api/ask/stream",
            data={
                "question": "What is this course about?",
                "user_email": student_user["email"],
                "user_role": student_user.get("role", "student"),
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            stream=True,
            timeout=90,
        )
        assert response.status_code == 200
        events = self._collect_sse_events(response)
        if len(events) >= 2:
            # Last event should be done
            last_event = events[-1]
            assert last_event.get("done") is True, \
                f"Expected last event to be 'done', got: {last_event}"
            # At least one delta before done
            delta_events = [e for e in events[:-1] if "delta" in e]
            assert len(delta_events) > 0, "No delta events before done event"
