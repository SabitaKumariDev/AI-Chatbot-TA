# ADR-0002: Background Job Queue Choice

**Status**: Accepted  
**Date**: December 2025  
**Decision Makers**: Staff Engineer, Tech Lead

---

## Context

Document ingestion in ClassroomRAG involves:
1. File upload (PDF, DOCX, PPTX, TXT)
2. Text extraction (CPU-bound, 1-30 seconds)
3. Chunking (fast)
4. Embedding generation (CPU/GPU-bound, 5-60 seconds)
5. Vector upsert (I/O-bound)

Currently, this happens synchronously in the HTTP request, causing:
- Long response times (30+ seconds for large PDFs)
- Request timeouts
- Poor UX (no progress feedback)
- Server resource exhaustion under load

We need a background job system that:
- Processes jobs asynchronously
- Provides progress tracking
- Handles failures with retry logic
- Scales horizontally

---

## Decision Drivers

1. **Reliability**: Jobs must not be lost
2. **Visibility**: Progress tracking and monitoring
3. **Scalability**: Add workers as load increases
4. **Simplicity**: Easy to understand and debug
5. **Ecosystem**: Good tooling and documentation

---

## Options Considered

### Option 1: Celery + Redis (SELECTED)

```python
# tasks.py
from celery import Celery

app = Celery('classroomrag', broker='redis://localhost:6379/0')

@app.task(bind=True, max_retries=3)
def ingest_document(self, document_id: str, file_path: str):
    try:
        # Processing logic
        self.update_state(state='PROGRESS', meta={'progress': 50})
    except Exception as exc:
        raise self.retry(exc=exc, countdown=60)
```

**Pros:**
- Industry standard, battle-tested
- Rich feature set (retry, priority, rate limiting)
- Excellent monitoring (Flower UI)
- Large community, extensive documentation
- Supports result backends for job status
- Task routing and priority queues
- Periodic tasks (beat) for maintenance jobs

**Cons:**
- More complex setup
- Higher memory footprint
- Overkill for simple use cases

### Option 2: RQ (Redis Queue)

```python
from rq import Queue
from redis import Redis

redis_conn = Redis()
q = Queue(connection=redis_conn)

job = q.enqueue(ingest_document, document_id, file_path)
```

**Pros:**
- Simpler API
- Lightweight
- Easy to understand internals
- Python-native

**Cons:**
- Limited feature set
- No built-in retry strategies
- Fewer monitoring options
- Less scalability tooling
- No task priority queues

### Option 3: arq (Async RQ)

```python
from arq import create_pool
from arq.connections import RedisSettings

async def ingest_document(ctx, document_id: str):
    # Processing logic
    pass
```

**Pros:**
- Async-native (matches FastAPI)
- Simple API
- Type hints support

**Cons:**
- Smaller community
- Less production experience
- Limited monitoring tools
- No Flower equivalent

### Option 4: Dramatiq

```python
import dramatiq

@dramatiq.actor
def ingest_document(document_id: str, file_path: str):
    # Processing logic
    pass
```

**Pros:**
- Modern design
- Good defaults
- Prometheus integration

**Cons:**
- Smaller ecosystem than Celery
- Fewer deployment guides
- Less enterprise adoption

---

## Decision

**We will use Celery + Redis**

Rationale:
1. **Proven at scale**: Used by Instagram, Mozilla, Stripe
2. **Rich ecosystem**: Flower monitoring, Prometheus exporters
3. **Retry patterns**: Built-in exponential backoff, max retries
4. **Task routing**: Can route CPU-heavy tasks to specific workers
5. **Result backend**: Track job status and progress
6. **Team familiarity**: Most Python developers know Celery
7. **Documentation**: Extensive guides for every use case

---

## Implementation Details

### Celery Configuration

```python
# celery_app.py
from celery import Celery

celery = Celery(
    'classroomrag',
    broker='redis://redis:6379/0',
    backend='redis://redis:6379/1',
    include=['app.tasks']
)

celery.conf.update(
    task_serializer='json',
    accept_content=['json'],
    result_serializer='json',
    timezone='UTC',
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,  # Re-queue if worker dies
    worker_prefetch_multiplier=1,  # Fair distribution
    task_default_queue='default',
    task_queues={
        'ingestion': {'exchange': 'ingestion', 'routing_key': 'ingestion'},
        'maintenance': {'exchange': 'maintenance', 'routing_key': 'maintenance'},
    },
    task_routes={
        'app.tasks.ingest_document': {'queue': 'ingestion'},
        'app.tasks.cleanup_vectors': {'queue': 'maintenance'},
    },
    task_default_retry_delay=60,
    task_max_retries=3,
)
```

### Task Definition

```python
# tasks.py
from celery import shared_task
from celery.exceptions import MaxRetriesExceededError

@shared_task(
    bind=True,
    max_retries=3,
    default_retry_delay=60,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=600,
)
def ingest_document(self, document_id: str, file_path: str):
    """
    Process document for RAG indexing.
    
    Progress states:
    - PENDING: Task waiting in queue
    - STARTED: Task picked up by worker
    - PROGRESS: Custom state for progress updates
    - SUCCESS: Task completed
    - FAILURE: Task failed after all retries
    """
    try:
        # Update progress
        self.update_state(state='PROGRESS', meta={
            'progress': 10,
            'status': 'Extracting text...'
        })
        
        # Extract text
        text = extract_text(file_path)
        
        self.update_state(state='PROGRESS', meta={
            'progress': 40,
            'status': 'Creating chunks...'
        })
        
        # Create chunks
        chunks = create_chunks(text)
        
        self.update_state(state='PROGRESS', meta={
            'progress': 60,
            'status': 'Generating embeddings...'
        })
        
        # Generate embeddings
        embeddings = embed_chunks(chunks)
        
        self.update_state(state='PROGRESS', meta={
            'progress': 80,
            'status': 'Storing vectors...'
        })
        
        # Store in Qdrant
        store_vectors(document_id, chunks, embeddings)
        
        return {
            'progress': 100,
            'status': 'completed',
            'total_chunks': len(chunks)
        }
        
    except Exception as exc:
        # Update document status to failed
        update_document_status(document_id, 'failed', str(exc))
        raise
```

### API Integration

```python
# server.py
from celery.result import AsyncResult

@router.post("/courses/{course_id}/documents/upload")
async def upload_document(course_id: str, file: UploadFile):
    # Save file
    file_path = save_file(file)
    
    # Create document record
    document = Document(course_id=course_id, status='pending')
    db.add(document)
    
    # Create job record
    job = IngestionJob(document_id=document.id, status='queued')
    db.add(job)
    
    # Enqueue task
    task = ingest_document.delay(str(document.id), file_path)
    job.celery_task_id = task.id
    db.commit()
    
    return {
        "document_id": document.id,
        "job_id": job.id,
        "status": "queued"
    }

@router.get("/jobs/{job_id}")
async def get_job_status(job_id: str):
    job = db.get(IngestionJob, job_id)
    
    if job.celery_task_id:
        result = AsyncResult(job.celery_task_id)
        if result.state == 'PROGRESS':
            return {
                "status": "running",
                "progress": result.info.get('progress', 0),
                "message": result.info.get('status', '')
            }
        elif result.state == 'SUCCESS':
            return {"status": "succeeded", "progress": 100}
        elif result.state == 'FAILURE':
            return {"status": "failed", "error": str(result.result)}
    
    return {"status": job.status, "progress": job.progress_pct}
```

### Docker Compose Services

```yaml
services:
  worker:
    build: ./backend
    command: celery -A app.celery_app worker --loglevel=info --concurrency=2
    depends_on:
      - redis
      - postgres
    environment:
      - CELERY_BROKER_URL=redis://redis:6379/0
      - CELERY_RESULT_BACKEND=redis://redis:6379/1
    volumes:
      - ./uploads:/app/uploads

  flower:
    build: ./backend
    command: celery -A app.celery_app flower --port=5555
    ports:
      - "5555:5555"
    depends_on:
      - worker
```

---

## Consequences

### Positive
- Reliable job processing with retries
- Real-time progress tracking
- Scalable worker pool
- Excellent monitoring via Flower

### Negative
- Additional infrastructure (Redis broker)
- Learning curve for team members
- More complex deployment

### Risks
- Redis single point of failure
  - **Mitigation**: Redis Sentinel or Cluster in production
- Worker memory leaks
  - **Mitigation**: `--max-tasks-per-child=100` to restart workers

---

## Monitoring

### Flower Dashboard
- Task status and history
- Worker health
- Queue lengths
- Task timing

### Prometheus Metrics
```python
# celery_exporter provides:
# - celery_task_sent_total
# - celery_task_succeeded_total
# - celery_task_failed_total
# - celery_worker_up
```

---

## References

- [Celery Documentation](https://docs.celeryq.dev/)
- [Celery Best Practices](https://docs.celeryq.dev/en/stable/userguide/tasks.html#best-practices)
- [Flower Monitoring](https://flower.readthedocs.io/)

---

**END OF ADR-0002**
