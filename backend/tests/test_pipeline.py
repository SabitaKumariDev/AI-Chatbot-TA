"""
Tests for Sprint P1a: Async Ingestion Pipeline (Redis + Celery).

Uses direct HTTP calls against the running backend (avoids event-loop conflicts
with the in-process motor client when using pytest-asyncio).

Celery task end-to-end tests use direct task.apply() (synchronous, no broker).
"""
import os
import sys
import uuid
import tempfile
import requests
import pytest
import pytest_asyncio
from pathlib import Path
from datetime import datetime, timezone

ROOT_DIR = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT_DIR))

from dotenv import load_dotenv
load_dotenv(ROOT_DIR / ".env")

# Base URL from env (same as what the frontend uses)
API_URL = os.environ.get(
    "API_URL",
    "http://localhost:8001/api"     # fallback for local runs
)


# ─── Helpers ──────────────────────────────────────────────────────────────────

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


def _login(email: str, password: str) -> str:
    _clear_auth_bucket()
    resp = requests.post(f"{API_URL}/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, f"Login failed ({email}): {resp.text}"
    return resp.json()["access_token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# ─── File Upload Enqueue ──────────────────────────────────────────────────────

def test_upload_enqueues_job():
    """Upload returns immediately with job_id + status=queued (non-blocking)."""
    token = _login("professor@classroom.edu", "ProfPass123!")
    content = b"Machine learning is a subset of artificial intelligence."
    resp = requests.post(
        f"{API_URL}/ingest/upload",
        headers=_auth(token),
        files={"file": ("test_ml.txt", content, "text/plain")},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert "job_id" in data
    assert data["status"] == "queued"
    assert data["filename"] == "test_ml.txt"
    assert "/api/jobs/" in data["message"]


def test_upload_with_course_enqueues_job():
    """Upload with course_id stores course on the job record."""
    token = _login("professor@classroom.edu", "ProfPass123!")
    # Ensure a course exists
    c = requests.post(
        f"{API_URL}/courses",
        headers=_auth(token),
        data={"name": "Pipeline Test Course", "code": "PTC101"},
    )
    course_id = c.json().get("id")
    if not course_id:
        courses = requests.get(f"{API_URL}/courses", headers=_auth(token))
        course_id = courses.json()["courses"][0]["id"]

    resp = requests.post(
        f"{API_URL}/ingest/upload",
        headers=_auth(token),
        files={"file": ("course_doc.txt", b"Neural nets learn from data.", "text/plain")},
        data={"course_id": course_id},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "queued"
    assert "job_id" in resp.json()


def test_url_ingest_enqueues_job():
    """URL ingest enqueues a job and returns job_id immediately."""
    token = _login("professor@classroom.edu", "ProfPass123!")
    resp = requests.post(
        f"{API_URL}/ingest/web",
        headers=_auth(token),
        data={"url": "https://example.com"},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert "job_id" in data
    assert data["status"] == "queued"
    assert data["url"] == "https://example.com"


# ─── Job Status & Listing ─────────────────────────────────────────────────────

def test_get_job_status():
    """GET /api/jobs/{job_id} returns correct fields; temp_file_path is hidden."""
    token = _login("professor@classroom.edu", "ProfPass123!")
    up = requests.post(
        f"{API_URL}/ingest/upload",
        headers=_auth(token),
        files={"file": ("gradient.txt", b"Gradient descent minimizes loss.", "text/plain")},
    )
    job_id = up.json()["job_id"]

    resp = requests.get(f"{API_URL}/jobs/{job_id}", headers=_auth(token))
    assert resp.status_code == 200
    job = resp.json()
    assert job["id"] == job_id
    assert job["status"] in ("queued", "processing", "completed", "failed", "retrying")
    assert "progress" in job
    assert "current_step" in job
    assert "temp_file_path" not in job   # must never be exposed


def test_get_job_not_found():
    """Fetching a non-existent job returns 404."""
    token = _login("professor@classroom.edu", "ProfPass123!")
    resp = requests.get(f"{API_URL}/jobs/{uuid.uuid4()}", headers=_auth(token))
    assert resp.status_code == 404


def test_job_cross_user_isolation():
    """Student cannot access a professor's job."""
    prof_token = _login("professor@classroom.edu", "ProfPass123!")
    # Register + login a student
    requests.post(f"{API_URL}/auth/register", json={
        "email": "isolation_stu@classrag.io",
        "full_name": "Isolation Student",
        "password": "Test1234!",
    })
    stu_token = _login("isolation_stu@classrag.io", "Test1234!")

    up = requests.post(
        f"{API_URL}/ingest/upload",
        headers=_auth(prof_token),
        files={"file": ("overfit.txt", b"Overfitting memorizes noise.", "text/plain")},
    )
    job_id = up.json()["job_id"]
    resp = requests.get(f"{API_URL}/jobs/{job_id}", headers=_auth(stu_token))
    assert resp.status_code == 404


def test_list_jobs():
    """GET /api/jobs returns the user's jobs; temp_file_path not exposed."""
    token = _login("professor@classroom.edu", "ProfPass123!")
    resp = requests.get(f"{API_URL}/jobs", headers=_auth(token))
    assert resp.status_code == 200
    data = resp.json()
    assert "jobs" in data
    assert isinstance(data["jobs"], list)
    for job in data["jobs"]:
        assert "temp_file_path" not in job


def test_list_jobs_requires_auth():
    """GET /api/jobs without a token returns 401/403."""
    resp = requests.get(f"{API_URL}/jobs")
    assert resp.status_code in (401, 403)


# ─── Validation ───────────────────────────────────────────────────────────────

def test_upload_unsupported_file_rejected():
    """Unsupported file type (.exe) returns 400 immediately."""
    token = _login("professor@classroom.edu", "ProfPass123!")
    resp = requests.post(
        f"{API_URL}/ingest/upload",
        headers=_auth(token),
        files={"file": ("virus.exe", b"MZ\x90\x00", "application/octet-stream")},
    )
    assert resp.status_code == 400


# ─── Celery Task End-to-End ───────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_celery_task_full_pipeline():
    """
    Directly invokes the Celery task (bypasses broker) to validate the full
    parse→chunk→embed→index→persist pipeline with a real TXT file.
    """
    import asyncio
    from tasks.ingestion import process_ingestion_job
    from motor.motor_asyncio import AsyncIOMotorClient

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".txt")
    tmp.write(b"Supervised learning uses labeled data to train classification models accurately.")
    tmp.close()

    job_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()

    mg = AsyncIOMotorClient(os.environ["MONGO_URL"])
    db = mg[os.environ["DB_NAME"]]
    await db.ingestion_jobs.insert_one({
        "id": job_id,
        "user_id": "professor@classroom.edu",
        "input_type": "file",
        "filename": "supervised.txt",
        "file_ext": "txt",
        "temp_file_path": tmp.name,
        "status": "queued",
        "progress": 0,
        "current_step": "queued",
        "created_at": now_iso,
        "updated_at": now_iso,
    })
    mg.close()

    # Run synchronously (bypasses broker entirely)
    result = process_ingestion_job.apply(args=[job_id])
    outcome = result.get(propagate=False)

    assert outcome.get("status") == "completed", f"Task failed: {outcome}"
    assert outcome["chunks_created"] > 0

    # Verify MongoDB record updated
    mg = AsyncIOMotorClient(os.environ["MONGO_URL"])
    db = mg[os.environ["DB_NAME"]]
    job = await db.ingestion_jobs.find_one({"id": job_id})
    mg.close()

    assert job["status"] == "completed"
    assert job["progress"] == 100
    assert job["chunks_created"] > 0
    assert job["document_id"] is not None


@pytest.mark.asyncio
async def test_celery_task_failure_persists_error():
    """Task with a missing file exhausts retries and sets status=failed."""
    from unittest.mock import patch
    from tasks.ingestion import process_ingestion_job
    from motor.motor_asyncio import AsyncIOMotorClient

    job_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()

    mg = AsyncIOMotorClient(os.environ["MONGO_URL"])
    db = mg[os.environ["DB_NAME"]]
    await db.ingestion_jobs.insert_one({
        "id": job_id,
        "user_id": "professor@classroom.edu",
        "input_type": "file",
        "filename": "ghost.txt",
        "file_ext": "txt",
        "temp_file_path": "/tmp/classrag_uploads/nonexistent_ghost_99999.txt",
        "status": "queued",
        "progress": 0,
        "current_step": "queued",
        "created_at": now_iso,
        "updated_at": now_iso,
    })
    mg.close()

    with patch.object(process_ingestion_job, "max_retries", 0):
        result = process_ingestion_job.apply(args=[job_id])
        result.get(propagate=False)

    mg = AsyncIOMotorClient(os.environ["MONGO_URL"])
    db = mg[os.environ["DB_NAME"]]
    job = await db.ingestion_jobs.find_one({"id": job_id})
    mg.close()

    assert job["status"] == "failed"
    assert job["error"] is not None and len(job["error"]) > 0
