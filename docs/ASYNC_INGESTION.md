# Async Ingestion Pipeline — Setup & Operations Guide

## Overview

The ClassroomRAG async ingestion pipeline replaces synchronous (blocking) file/URL ingestion
with a Celery-based background job queue. Uploads return **immediately** with a `job_id`.
Progress is tracked in MongoDB and polled by the frontend every 2 seconds.

```
User uploads file/URL
        │
        ▼
POST /api/ingest/upload  (returns job_id + status="queued" instantly)
        │
        ▼
Celery Task Queue (Redis broker)
        │
        ▼
Worker: parse → chunk → embed → index → persist
        │
        ▼
MongoDB ingestion_jobs collection (status, progress, error)
        │
        ▼
Frontend polls GET /api/jobs/{job_id} every 2s → shows progress bar
```

---

## Job Lifecycle

| Stage      | progress | current_step |
|------------|----------|--------------|
| Queued     | 0%       | queued       |
| Parsing    | 15%      | parsing      |
| Chunking   | 40%      | chunking     |
| Embedding  | 65%      | embedding    |
| Indexing   | 85%      | indexing     |
| Complete   | 100%     | completed    |
| Failed     | —        | failed       |
| Retrying   | —        | retrying (N/3) |

---

## New API Endpoints

| Method | Path                       | Auth     | Description                     |
|--------|----------------------------|----------|---------------------------------|
| GET    | `/api/jobs/{job_id}`       | Required | Fetch single job status         |
| GET    | `/api/jobs?limit=20`       | Required | List current user's recent jobs |
| POST   | `/api/ingest/upload`       | Required | Enqueue file ingestion job      |
| POST   | `/api/ingest/web`          | Required | Enqueue URL ingestion job       |

### POST /api/ingest/upload response
```json
{
  "job_id": "uuid",
  "status": "queued",
  "filename": "lecture1.pdf",
  "message": "Ingestion of 'lecture1.pdf' queued — track progress via GET /api/jobs/<id>"
}
```

### GET /api/jobs/{job_id} response
```json
{
  "id": "uuid",
  "user_id": "professor@classroom.edu",
  "course_id": "uuid-or-null",
  "input_type": "file",
  "filename": "lecture1.pdf",
  "status": "completed",
  "progress": 100,
  "current_step": "completed",
  "chunks_created": 42,
  "document_id": "uuid",
  "created_at": "2026-02-01T12:00:00+00:00",
  "updated_at": "2026-02-01T12:00:30+00:00"
}
```

---

## New Environment Variables

Add to `/app/backend/.env`:

```env
REDIS_URL=redis://localhost:6379/0
CELERY_BROKER_URL=redis://localhost:6379/0
CELERY_RESULT_BACKEND=redis://localhost:6379/1
```

---

## Running Locally

### 1. Install Redis
```bash
# Ubuntu/Debian
sudo apt-get install redis-server

# macOS
brew install redis
```

### 2. Start Redis
```bash
redis-server --port 6379
```

### 3. Start Celery Worker
```bash
cd /app/backend
celery -A celery_app worker --loglevel=info --concurrency=1 -n classrag@%h
```

### 4. Start FastAPI backend (normal)
```bash
cd /app/backend
uvicorn server:app --host 0.0.0.0 --port 8001 --reload
```

### Supervisor (production — already configured)
Both `redis` and `celery-worker` are registered in supervisor:
```
/etc/supervisor/conf.d/supervisord_celery.conf
```
Start with: `sudo supervisorctl start redis celery-worker`

---

## Reliability Design

- **Retries**: Up to 3 retries with exponential backoff (30s, 60s, 120s)
- **Failure persistence**: Error message stored in `ingestion_jobs.error`
- **Idempotency**: Each job has a unique `job_id`; re-running a failed job creates a new record
- **Temp file cleanup**: Deleted after task completes or exhausts retries
- **ChromaDB safety**: Single Celery worker (`--concurrency=1`) prevents concurrent write conflicts
- **Late ack**: Tasks only acknowledged after completion (`acks_late=True`)
- **Auth isolation**: Jobs are scoped by `user_id` — users cannot see each other's jobs

---

## Testing

```bash
cd /app/backend
python -m pytest tests/test_pipeline.py -v
```

Key test scenarios:
- File upload enqueuing returns job_id immediately
- Job status endpoint returns correct fields
- Cross-user job isolation (user A cannot see user B's jobs)
- Unsupported file type returns 400
- Celery task runs end-to-end (parse/chunk/embed/index)
- Failed task persists error message

---

## Known Limitations

1. **Single worker**: `--concurrency=1` avoids ChromaDB write conflicts but limits throughput.
   For higher concurrency, migrate to Qdrant (supports parallel writes) — planned in Roadmap.
2. **Temp files in /tmp**: Files stored at `/tmp/classrag_uploads/` are lost on system restart.
   Incomplete jobs may show as "processing" after a pod restart.
3. **No job cancellation**: Jobs cannot be cancelled once enqueued.
4. **URL ingestion rate**: No rate limiting on URL crawling yet (P1b).

---

## Architecture Files

| File                              | Purpose                                   |
|-----------------------------------|-------------------------------------------|
| `/app/backend/celery_app.py`      | Celery app configuration                  |
| `/app/backend/tasks/ingestion.py` | `process_ingestion_job` Celery task       |
| `/app/backend/models.py`          | `IngestionJob` Pydantic model             |
| `/app/backend/server.py`          | Updated endpoints + new `/api/jobs/*`     |
| `/etc/supervisor/conf.d/supervisord_celery.conf` | Supervisor entries for Redis + Celery |
