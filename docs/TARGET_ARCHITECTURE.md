# Target Architecture - ClassroomRAG SaaS

**Version**: 1.0  
**Date**: December 2025  
**Status**: Proposed

---

## 1. High-Level Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              CLIENTS                                         │
│   ┌──────────────┐    ┌──────────────┐    ┌──────────────┐                  │
│   │  React Web   │    │  Mobile Web  │    │  API Client  │                  │
│   │  (Students)  │    │  (Professors)│    │  (Integra.)  │                  │
│   └──────┬───────┘    └──────┬───────┘    └──────┬───────┘                  │
└──────────┼───────────────────┼───────────────────┼──────────────────────────┘
           │                   │                   │
           └───────────────────┼───────────────────┘
                               │ HTTPS
                               ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                          INGRESS / LOAD BALANCER                            │
│                     (nginx / Kubernetes Ingress)                            │
│                       Rate Limiting (Redis)                                 │
└─────────────────────────────────────┬───────────────────────────────────────┘
                                      │
        ┌─────────────────────────────┼─────────────────────────────┐
        │                             │                             │
        ▼                             ▼                             ▼
┌───────────────┐           ┌─────────────────┐           ┌─────────────────┐
│   FRONTEND    │           │   API SERVICE   │           │  WORKER SERVICE │
│   (React)     │           │   (FastAPI)     │           │  (Celery)       │
│   Port 3000   │           │   Port 8001     │           │  Background     │
│               │           │                 │           │                 │
│ - Auth UI     │           │ - REST API      │           │ - Ingestion     │
│ - Chat        │           │ - JWT Auth      │           │ - Embedding     │
│ - Upload      │           │ - RBAC          │           │ - Reindexing    │
│ - Admin       │           │ - Rate Limit    │           │ - Cleanup       │
└───────────────┘           └────────┬────────┘           └────────┬────────┘
                                     │                             │
                                     │      ┌──────────────────────┘
                                     │      │
        ┌────────────────────────────┼──────┼────────────────────────┐
        │                            │      │                        │
        ▼                            ▼      ▼                        ▼
┌───────────────┐           ┌───────────────┐           ┌───────────────────┐
│   POSTGRES    │           │    REDIS      │           │      QDRANT       │
│   (Primary)   │           │               │           │   (Vector DB)     │
│               │           │ - Job Queue   │           │                   │
│ - Users       │           │ - Rate Limits │           │ - Embeddings      │
│ - Workspaces  │           │ - Cache       │           │ - Payload Filter  │
│ - Courses     │           │ - Sessions    │           │   (Multi-tenant)  │
│ - Documents   │           │               │           │                   │
│ - Logs        │           │               │           │                   │
│ - Jobs        │           │               │           │                   │
└───────────────┘           └───────────────┘           └───────────────────┘
        │
        ▼
┌───────────────┐
│    OLLAMA     │
│   (LLM Host)  │
│               │
│ - llama3:8b   │
│ - GPU/CPU     │
└───────────────┘

┌─────────────────────────────────────────────────────────────────────────────┐
│                           OBSERVABILITY                                      │
│   ┌───────────────┐    ┌───────────────┐    ┌───────────────┐              │
│   │  Prometheus   │───▶│    Grafana    │    │ OpenTelemetry │              │
│   │  (Metrics)    │    │  (Dashboards) │    │   (Tracing)   │              │
│   └───────────────┘    └───────────────┘    └───────────────┘              │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Service Descriptions

### 2.1 API Service (FastAPI)

**Responsibilities:**
- REST API for all client interactions
- JWT authentication with access + refresh tokens
- RBAC enforcement (admin/instructor/student)
- Request validation and rate limiting
- Synchronous queries (chat, document list)
- Job submission to worker queue

**Key Endpoints (Redesigned):**
```
Authentication:
  POST /api/auth/register
  POST /api/auth/login
  POST /api/auth/refresh
  POST /api/auth/logout
  GET  /api/auth/me

Workspaces:
  GET    /api/workspaces
  POST   /api/workspaces
  GET    /api/workspaces/{id}
  PUT    /api/workspaces/{id}
  DELETE /api/workspaces/{id}

Courses:
  GET    /api/workspaces/{ws_id}/courses
  POST   /api/workspaces/{ws_id}/courses
  GET    /api/courses/{id}
  PUT    /api/courses/{id}
  DELETE /api/courses/{id}

Documents:
  GET    /api/courses/{course_id}/documents
  POST   /api/courses/{course_id}/documents/upload  # Returns job_id
  POST   /api/courses/{course_id}/documents/url     # Returns job_id
  GET    /api/documents/{id}
  DELETE /api/documents/{id}
  GET    /api/documents/{id}/status

Chat:
  POST   /api/courses/{course_id}/chat
  GET    /api/courses/{course_id}/conversations
  GET    /api/conversations/{id}/messages

Jobs:
  GET    /api/jobs/{id}        # Job status + progress
  POST   /api/jobs/{id}/retry  # Retry failed job

Admin:
  GET    /api/admin/stats
  GET    /api/admin/users
  PUT    /api/admin/users/{id}/role
```

### 2.2 Worker Service (Celery)

**Responsibilities:**
- Background document processing
- Text extraction from files
- Chunking and embedding generation
- Vector store upserts
- Document versioning and re-indexing
- Cleanup of orphaned vectors

**Job Types:**
```python
# Ingestion Jobs
ingest_document(document_id: str, file_path: str)
ingest_url(document_id: str, url: str)
reindex_document(document_id: str)

# Maintenance Jobs
cleanup_orphaned_vectors(workspace_id: str)
recalculate_stats(workspace_id: str)
```

### 2.3 Vector Database (Qdrant)

**Why Qdrant over ChromaDB:**
- Native payload filtering (workspace_id, course_id)
- Better multi-tenant isolation
- Production-ready clustering
- REST + gRPC APIs
- Snapshot/backup support

**Collection Strategy (ADR-0001):**
Single collection with payload filters:
```json
{
  "id": "chunk-uuid",
  "vector": [0.1, 0.2, ...],
  "payload": {
    "workspace_id": "ws-123",
    "course_id": "course-456",
    "document_id": "doc-789",
    "document_version": 2,
    "chunk_index": 0,
    "text": "...",
    "source_type": "pdf",
    "page_number": 1,
    "heading": "Introduction"
  }
}
```

---

## 3. Data Model / ERD

```
┌──────────────────┐       ┌──────────────────┐       ┌──────────────────┐
│     USERS        │       │   WORKSPACES     │       │     COURSES      │
├──────────────────┤       ├──────────────────┤       ├──────────────────┤
│ id (PK)          │       │ id (PK)          │       │ id (PK)          │
│ email (unique)   │       │ name             │       │ workspace_id (FK)│
│ full_name        │       │ slug (unique)    │       │ name             │
│ password_hash    │       │ created_at       │       │ description      │
│ role             │       │ updated_at       │       │ created_by (FK)  │
│ created_at       │       │ owner_id (FK)    │       │ created_at       │
│ updated_at       │       │ settings (JSON)  │       │ updated_at       │
│ is_active        │       └────────┬─────────┘       │ settings (JSON)  │
└────────┬─────────┘                │                 └────────┬─────────┘
         │                          │                          │
         │    ┌─────────────────────┴──────────────────┐       │
         │    │                                        │       │
         │    ▼                                        │       │
         │  ┌──────────────────┐                       │       │
         │  │ WORKSPACE_MEMBERS│                       │       │
         │  ├──────────────────┤                       │       │
         │  │ id (PK)          │                       │       │
         │  │ workspace_id (FK)│◀──────────────────────┘       │
         │  │ user_id (FK)     │◀──────────────────────────────┤
         └─▶│ role (enum)      │  admin/instructor/student     │
            │ joined_at        │                               │
            └──────────────────┘                               │
                                                               │
┌──────────────────┐       ┌──────────────────┐               │
│    DOCUMENTS     │       │  CONVERSATIONS   │               │
├──────────────────┤       ├──────────────────┤               │
│ id (PK)          │       │ id (PK)          │               │
│ course_id (FK)   │◀──────┤ course_id (FK)   │◀──────────────┘
│ filename         │       │ user_id (FK)     │
│ source_type      │       │ title            │
│ source_url       │       │ created_at       │
│ version          │       │ updated_at       │
│ content_hash     │       └────────┬─────────┘
│ total_chunks     │                │
│ status           │                │
│ uploaded_by (FK) │                ▼
│ created_at       │       ┌──────────────────┐
│ updated_at       │       │    MESSAGES      │
│ error_message    │       ├──────────────────┤
└────────┬─────────┘       │ id (PK)          │
         │                 │ conversation_id  │
         │                 │ role (user/asst) │
         │                 │ content          │
         │                 │ citations (JSON) │
         │                 │ confidence       │
         │                 │ latency_ms       │
         │                 │ created_at       │
         │                 └──────────────────┘
         │
         ▼
┌──────────────────┐       ┌──────────────────┐
│   INGESTION_JOBS │       │   QUERY_LOGS     │
├──────────────────┤       ├──────────────────┤
│ id (PK)          │       │ id (PK)          │
│ document_id (FK) │       │ course_id (FK)   │
│ job_type         │       │ user_id (FK)     │
│ status           │       │ question         │
│ progress_pct     │       │ answer           │
│ error_message    │       │ citations (JSON) │
│ retry_count      │       │ sources_used     │
│ started_at       │       │ latency_ms       │
│ completed_at     │       │ confidence       │
│ created_at       │       │ found_answer     │
└──────────────────┘       │ created_at       │
                           └──────────────────┘
```

---

## 4. Request Flow Examples

### 4.1 Document Upload Flow

```
1. User uploads file to POST /api/courses/{id}/documents/upload
2. API validates auth + RBAC (instructor/admin only)
3. API creates Document record (status=pending)
4. API creates IngestionJob record
5. API enqueues Celery task with document_id
6. API returns {document_id, job_id, status: "queued"}
7. Worker picks up job
8. Worker extracts text (pdf/docx/etc)
9. Worker creates chunks
10. Worker generates embeddings
11. Worker upserts to Qdrant with payload filters
12. Worker updates Document (status=completed, total_chunks)
13. Worker updates Job (status=succeeded, progress=100)
```

### 4.2 Chat Query Flow

```
1. User sends POST /api/courses/{id}/chat with question
2. API validates auth + course membership
3. API creates/gets Conversation record
4. API embeds question using SentenceTransformer
5. API queries Qdrant with filters: {course_id: id}
6. API performs BM25 reranking on results
7. API builds prompt with retrieved context
8. API calls Ollama for generation
9. API parses response + extracts citations
10. API calculates confidence score
11. If confidence < threshold:
    - Returns "I don't have enough information..."
12. Else:
    - Returns answer with citations
13. API logs to QueryLog
14. API stores Message in Conversation
```

---

## 5. Technology Choices Summary

| Layer | Technology | Justification |
|-------|------------|---------------|
| API Framework | FastAPI | Existing, async, good perf |
| Database | PostgreSQL | Relational, ACID, migrations |
| Migrations | Alembic | Standard for SQLAlchemy |
| Vector DB | Qdrant | Multi-tenant, payload filters |
| Job Queue | Celery + Redis | Mature, monitoring tools |
| Cache/Rate Limit | Redis | Standard, versatile |
| LLM | Ollama | Local, free, configurable |
| Embeddings | all-MiniLM-L6-v2 | Lightweight, good quality |
| Auth | JWT (access+refresh) | Stateless, standard |
| Frontend | React | Existing, component-based |
| Monitoring | Prometheus + Grafana | Standard, comprehensive |
| Tracing | OpenTelemetry | Vendor-neutral |

---

## 6. Security Architecture

### 6.1 Authentication Flow

```
Login:
  POST /api/auth/login {email, password}
  └─▶ Returns {access_token (15min), refresh_token (7d)}

API Request:
  Authorization: Bearer <access_token>
  └─▶ Validates JWT, extracts user_id
  └─▶ Checks workspace membership
  └─▶ Enforces RBAC rules

Token Refresh:
  POST /api/auth/refresh {refresh_token}
  └─▶ Validates refresh token
  └─▶ Returns new {access_token, refresh_token}
```

### 6.2 RBAC Matrix

| Action | Admin | Instructor | Student |
|--------|-------|------------|---------|
| Create workspace | ✅ | ❌ | ❌ |
| Manage workspace members | ✅ | ❌ | ❌ |
| Create course | ✅ | ✅ | ❌ |
| Upload documents | ✅ | ✅ | ❌ |
| Delete documents | ✅ | ✅ | ❌ |
| Ask questions | ✅ | ✅ | ✅ |
| View conversations | ✅ | ✅ | Own only |
| View stats | ✅ | Course only | ❌ |

---

## 7. Deployment Architecture

### 7.1 Docker Compose (Local Dev)

```yaml
services:
  api:        # FastAPI on :8001
  frontend:   # React on :3000
  worker:     # Celery worker
  postgres:   # Primary DB on :5432
  redis:      # Queue + cache on :6379
  qdrant:     # Vectors on :6333
  ollama:     # LLM on :11434
  prometheus: # Metrics on :9090
  grafana:    # Dashboards on :3001
```

### 7.2 Production (Cloud VM)

```
┌─────────────────────────────────────────────────────────────┐
│                     Cloud VM (8GB+ RAM)                     │
│                                                             │
│   ┌─────────────┐  ┌─────────────┐  ┌─────────────┐        │
│   │   nginx     │  │   certbot   │  │  supervisor │        │
│   │  (reverse   │  │   (TLS)     │  │  (process   │        │
│   │   proxy)    │  │             │  │   manager)  │        │
│   └─────────────┘  └─────────────┘  └─────────────┘        │
│                                                             │
│   ┌───────────────────────────────────────────────────┐    │
│   │              Docker Compose Stack                  │    │
│   │                                                    │    │
│   │   api  worker  postgres  redis  qdrant  ollama   │    │
│   │                                                    │    │
│   └───────────────────────────────────────────────────┘    │
│                                                             │
│   Volumes: /data/postgres, /data/qdrant, /data/redis       │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

---

## 8. Scaling Considerations

### 8.1 Horizontal Scaling

| Component | Scale Strategy |
|-----------|----------------|
| API | Multiple replicas behind LB |
| Workers | Add more Celery workers |
| PostgreSQL | Read replicas |
| Qdrant | Cluster mode (3+ nodes) |
| Redis | Sentinel/Cluster |

### 8.2 Performance Targets

| Metric | Target |
|--------|--------|
| API response (p95) | < 200ms |
| Chat response (p95) | < 3s |
| Ingestion throughput | 10 docs/min |
| Concurrent users | 50+ |
| Vector search (p95) | < 50ms |

---

**END OF TARGET ARCHITECTURE**
