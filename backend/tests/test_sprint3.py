"""
Sprint 3 backend tests: multi-tenancy (courses), conversation persistence,
professor-only access controls.
"""
import pytest
import requests
import os
import uuid

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')

# ─── Helpers ─────────────────────────────────────────────────────────────────

def _clear_auth_bucket():
    """Clear auth rate-limit buckets for localhost so test logins never get blocked."""
    try:
        import redis as _redis
        REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
        r = _redis.from_url(REDIS_URL, decode_responses=True, socket_connect_timeout=1)
        r.delete("rl:auth:ip:127.0.0.1")
        r.delete("rl:auth:ip:::1")
    except Exception:
        pass

# ─── Fixtures ────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def api():
    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})
    return session

@pytest.fixture(scope="module")
def prof_token(api):
    _clear_auth_bucket()
    resp = api.post(f"{BASE_URL}/api/auth/login", json={
        "email": "professor@classroom.edu",
        "password": "ProfPass123!"
    })
    if resp.status_code != 200:
        pytest.skip(f"Professor login failed: {resp.text}")
    return resp.json()["access_token"]

@pytest.fixture(scope="module")
def prof_user(api):
    _clear_auth_bucket()
    resp = api.post(f"{BASE_URL}/api/auth/login", json={
        "email": "professor@classroom.edu",
        "password": "ProfPass123!"
    })
    if resp.status_code != 200:
        pytest.skip(f"Professor login failed: {resp.text}")
    return resp.json()["user"]

@pytest.fixture(scope="module")
def student_token(api):
    _clear_auth_bucket()
    resp = api.post(f"{BASE_URL}/api/auth/login", json={
        "email": "testuser@classrag.io",
        "password": "Test1234!"
    })
    if resp.status_code != 200:
        pytest.skip(f"Student login failed: {resp.text}")
    return resp.json()["access_token"]

@pytest.fixture(scope="module")
def prof_headers(prof_token):
    return {"Authorization": f"Bearer {prof_token}"}

@pytest.fixture(scope="module")
def student_headers(student_token):
    return {"Authorization": f"Bearer {student_token}"}


# ─── Health check ────────────────────────────────────────────────────────────

class TestHealth:
    """Backend health check"""

    def test_health_returns_200(self, api):
        resp = api.get(f"{BASE_URL}/api/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data.get("status") == "healthy"
        assert "database" in data


# ─── Auth ─────────────────────────────────────────────────────────────────────

class TestAuth:
    """Authentication tests"""

    @pytest.fixture(autouse=True)
    def clear_auth_rl(self):
        """Clear auth rate-limit bucket before each auth test."""
        _clear_auth_bucket()

    def test_professor_login(self, api):
        resp = api.post(f"{BASE_URL}/api/auth/login", json={
            "email": "professor@classroom.edu", "password": "ProfPass123!"
        })
        assert resp.status_code == 200
        data = resp.json()
        assert "access_token" in data
        assert data["user"]["role"] == "professor"

    def test_student_login(self, api):
        resp = api.post(f"{BASE_URL}/api/auth/login", json={
            "email": "testuser@classrag.io", "password": "Test1234!"
        })
        assert resp.status_code == 200
        data = resp.json()
        assert "access_token" in data
        assert data["user"]["role"] == "student"

    def test_student_registration_no_code(self, api):
        """New student registration without professor code → role=student"""
        unique_email = f"TEST_student_{uuid.uuid4().hex[:8]}@classrag.io"
        resp = api.post(f"{BASE_URL}/api/auth/register", json={
            "email": unique_email,
            "password": "StudentPass123!",
            "full_name": "Test Student Sprint3"
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["user"]["role"] == "student"
        assert data["user"]["email"] == unique_email

    def test_professor_registration_with_code(self, api):
        """Registration with correct professor code → role=professor"""
        unique_email = f"TEST_prof_{uuid.uuid4().hex[:8]}@classrag.io"
        resp = api.post(f"{BASE_URL}/api/auth/register", json={
            "email": unique_email,
            "password": "ProfPass123!",
            "full_name": "Test Professor Sprint3",
            "professor_code": "classroom-rag-prof-2026"
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["user"]["role"] == "professor"

    def test_invalid_login(self, api):
        resp = api.post(f"{BASE_URL}/api/auth/login", json={
            "email": "nobody@nowhere.com", "password": "WrongPass"
        })
        assert resp.status_code == 401

    def test_protected_endpoint_no_token(self, api):
        resp = api.get(f"{BASE_URL}/api/courses")
        assert resp.status_code == 403


# ─── Courses ──────────────────────────────────────────────────────────────────

class TestCourses:
    """Course CRUD and access control"""

    def test_professor_can_create_course(self, api, prof_headers):
        resp = api.post(
            f"{BASE_URL}/api/courses",
            data={"name": "TEST_Machine Learning", "code": "TEST_ML501", "description": "Test course"},
            headers={**prof_headers, "Content-Type": "application/x-www-form-urlencoded"}
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["name"] == "TEST_Machine Learning"
        assert data["code"] == "TEST_ML501"
        assert "id" in data

    def test_course_persists_after_create(self, api, prof_headers):
        """Create course → GET /api/courses should contain it"""
        # Create
        resp = api.post(
            f"{BASE_URL}/api/courses",
            data={"name": "TEST_Persist Course", "code": "TEST_PC100"},
            headers={**prof_headers, "Content-Type": "application/x-www-form-urlencoded"}
        )
        assert resp.status_code == 200
        course_id = resp.json()["id"]

        # Verify in list
        list_resp = api.get(f"{BASE_URL}/api/courses", headers=prof_headers)
        assert list_resp.status_code == 200
        ids = [c["id"] for c in list_resp.json()["courses"]]
        assert course_id in ids

    def test_student_cannot_create_course(self, api, student_headers):
        """Students should get 403 when trying to create a course"""
        resp = api.post(
            f"{BASE_URL}/api/courses",
            data={"name": "Unauthorized Course", "code": "UNAUTH999"},
            headers={**student_headers, "Content-Type": "application/x-www-form-urlencoded"}
        )
        assert resp.status_code == 403

    def test_professor_list_courses(self, api, prof_headers):
        resp = api.get(f"{BASE_URL}/api/courses", headers=prof_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert "courses" in data
        assert isinstance(data["courses"], list)

    def test_student_list_courses(self, api, student_headers):
        """Students can list courses (all)"""
        resp = api.get(f"{BASE_URL}/api/courses", headers=student_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert "courses" in data


# ─── Conversations ────────────────────────────────────────────────────────────

class TestConversations:
    """Conversation listing and message retrieval"""

    def test_list_conversations_returns_200(self, api, student_headers):
        resp = api.get(f"{BASE_URL}/api/conversations", headers=student_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert "conversations" in data
        assert isinstance(data["conversations"], list)

    def test_list_conversations_professor(self, api, prof_headers):
        resp = api.get(f"{BASE_URL}/api/conversations", headers=prof_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert "conversations" in data

    def test_get_conversation_messages_not_found(self, api, student_headers):
        """Non-existent conversation_id returns 404"""
        resp = api.get(
            f"{BASE_URL}/api/conversations/nonexistent-id-12345/messages",
            headers=student_headers
        )
        assert resp.status_code == 404

    def test_get_conversation_messages_wrong_user(self, api, prof_headers, student_headers):
        """Student can't read professor's private conversation"""
        # Get professor conversations
        resp = api.get(f"{BASE_URL}/api/conversations", headers=prof_headers)
        convs = resp.json().get("conversations", [])
        if not convs:
            pytest.skip("Professor has no conversations to test access isolation")
        conv_id = convs[0]["id"]
        # Student tries to read professor's conversation
        student_resp = api.get(
            f"{BASE_URL}/api/conversations/{conv_id}/messages",
            headers=student_headers
        )
        assert student_resp.status_code == 404  # Not visible to student


# ─── Ask / Stream ─────────────────────────────────────────────────────────────

class TestAskStream:
    """Streaming chat endpoint – conversation_id returned in done event"""

    def test_ask_stream_returns_200(self, api, student_headers):
        """POST /api/ask/stream should return a streaming 200"""
        resp = api.post(
            f"{BASE_URL}/api/ask/stream",
            data={"question": "What is machine learning?"},
            headers={**student_headers, "Content-Type": "application/x-www-form-urlencoded"},
            stream=True,
            timeout=60,
        )
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers.get("Content-Type", "")

    def test_ask_stream_contains_done_event_with_conversation_id(self, api, student_headers):
        """The done event should include conversation_id (Sprint 3 feature)"""
        resp = api.post(
            f"{BASE_URL}/api/ask/stream",
            data={"question": "Briefly, what is supervised learning?"},
            headers={**student_headers, "Content-Type": "application/x-www-form-urlencoded"},
            stream=True,
            timeout=60,
        )
        assert resp.status_code == 200

        done_event = None
        import json as json_module
        for line in resp.iter_lines():
            if line:
                decoded = line.decode("utf-8") if isinstance(line, bytes) else line
                if decoded.startswith("data: "):
                    try:
                        event = json_module.loads(decoded[6:])
                        if event.get("done"):
                            done_event = event
                            break
                    except Exception:
                        pass
        assert done_event is not None, "No done event received from stream"
        assert "conversation_id" in done_event, f"conversation_id missing from done event: {done_event}"
        assert done_event["conversation_id"] is not None

    def test_ask_stream_persists_conversation(self, api, student_headers):
        """After streaming, conversation should appear in /api/conversations"""
        # Stream a question
        question = f"TEST persistence check {uuid.uuid4().hex[:6]}"
        resp = api.post(
            f"{BASE_URL}/api/ask/stream",
            data={"question": question},
            headers={**student_headers, "Content-Type": "application/x-www-form-urlencoded"},
            stream=True,
            timeout=60,
        )
        assert resp.status_code == 200

        conv_id = None
        import json as json_module
        for line in resp.iter_lines():
            if line:
                decoded = line.decode("utf-8") if isinstance(line, bytes) else line
                if decoded.startswith("data: "):
                    try:
                        event = json_module.loads(decoded[6:])
                        if event.get("done") and event.get("conversation_id"):
                            conv_id = event["conversation_id"]
                            break
                    except Exception:
                        pass

        assert conv_id is not None, "No conversation_id returned by stream"

        # Verify conversation is retrievable
        import time
        time.sleep(1)  # Give background task a moment to save
        msgs_resp = api.get(
            f"{BASE_URL}/api/conversations/{conv_id}/messages",
            headers=student_headers
        )
        assert msgs_resp.status_code == 200
        data = msgs_resp.json()
        assert "messages" in data

    def test_ask_no_auth_returns_403(self, api):
        resp = api.post(
            f"{BASE_URL}/api/ask/stream",
            data={"question": "hello"},
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=10
        )
        assert resp.status_code == 403
