# ClassroomRAG - Product Requirements Document

**Version**: 4.0 (P1a Async Ingestion Pipeline Complete)
**Last Updated**: February 2026

---

## Original Problem Statement

Transform the existing ClassroomRAG (React + FastAPI) into a production-grade, multi-tenant SaaS RAG/Agent system with:
- Multi-tenant isolation (RBAC, workspaces/courses)
- Background ingestion pipelines (Celery/Redis)
- Retrieval quality upgrades
- Persistence & monitoring
- Evaluation harnesses

Use OpenAI GPT integration (not local Ollama). Work in-place iteratively.

---

## Architecture

- **Backend**: FastAPI (`/app/backend/server.py`)
- **Database**: MongoDB (users, documents, courses, workspaces, conversations, messages, query_logs, ingestion_jobs)
- **Vector DB**: ChromaDB with course_id metadata filters
- **Task Queue**: Celery + Redis (broker=redis://localhost:6379/0)
- **LLM**: OpenAI GPT-5.2 via Emergent LLM Key proxy (`emergentintegrations`)
- **Auth**: JWT (24h tokens), persisted in `localStorage`
- **Frontend**: React (monolithic App.js, to be split in future)

---

## Key DB Schema

- `users`: {id, email, full_name, role, hashed_password, created_at}
- `workspaces`: {id, name, description, owner_id, created_at}
- `courses`: {id, name, code, description, workspace_id, instructor_id, created_at}
- `conversations`: {id, user_id, title, course_id, message_count, created_at, updated_at}
- `messages`: {id, conversation_id, role, content, citations, tokens_used, created_at}
- `documents`: {id, filename, source_type, total_chunks, uploaded_by, course_id, status, uploaded_at}
- `ingestion_jobs`: {id, user_id, workspace_id, course_id, input_type, filename, file_ext, url, status, progress, current_step, error, document_id, chunks_created, created_at, updated_at}
- `query_logs`: {id, question, answer, user_id, user_role, sources_used, latency_ms, token_count, timestamp, found_answer}

---

## What's Been Implemented

### v0.1.0 — Baseline
- FastAPI server, JWT auth, MongoDB metadata, ChromaDB vector store
- Document ingestion (PDF, DOCX, PPTX, TXT, Web), hybrid retrieval (vector + BM25)

### v0.3.0 — Sprint 1: SSE Streaming Chat
- `POST /api/ask/stream` with StreamingResponse + SSE
- Real OpenAI GPT-5.2 via emergentintegrations (litellm proxy)

### v0.4.0 — Sprint 2: Auth Enforcement
- JWT enforcement on all protected routes
- localStorage session persistence

### v0.5.0 — Sprint 3: Multi-Tenancy + Conversations
- Courses (POST/GET /api/courses), Workspaces (POST/GET /api/workspaces)
- Conversation persistence: GET/DELETE /api/conversations, messages saved per chat
- Multi-tenant ChromaDB filtering by course_id
- Professor seeding (seed.py), professor registration via PROFESSOR_CODE
- Frontend: conversation sidebar, course selectors, course creation panel, professor-code register toggle

### v0.6.0 — P1a: Async Ingestion Pipeline
- Redis + Celery for background ingestion (replaces synchronous blocking uploads)
- `IngestionJob` model with lifecycle: queued → parsing → chunking → embedding → indexing → completed/failed/retrying
- `POST /api/ingest/upload` and `POST /api/ingest/web` now enqueue Celery jobs, return `{job_id}` immediately
- `GET /api/jobs/{job_id}`, `GET /api/jobs` — progress tracking endpoints
- Celery task retries (3 attempts, 30/60/120s exponential backoff)
- Temp file cleanup after task completion or final failure
- Frontend Upload tab: real-time progress polling (2s), job list with status/progress bars, URL ingest form
- Supervisor entries: redis (port 6379) + celery-worker (concurrency=1)
- 11 pipeline tests (test_pipeline.py) — all passing

---

## API Endpoints

### Auth
- `POST /api/auth/register` — role set by professor_code (optional)
- `POST /api/auth/login` → `{access_token, user}`
- `GET /api/auth/me`

### Ingestion (now async)
- `POST /api/ingest/upload` (file + optional course_id) → `{job_id, status="queued"}`
- `POST /api/ingest/web` (url + optional course_id) → `{job_id, status="queued"}`

### Ingestion Job Tracking
- `GET /api/jobs/{job_id}` — single job status (user-scoped)
- `GET /api/jobs?limit=20&course_id=...` — list user's jobs

### Query
- `POST /api/ask` — blocking JSON response
- `POST /api/ask/stream` — SSE streaming with conversation persistence

### Multi-Tenant
- `POST/GET /api/workspaces`
- `POST/GET/DELETE /api/courses`
- `GET /api/conversations`, `GET /api/conversations/{id}/messages`, `DELETE /api/conversations/{id}`

### Admin (professor only)
- `POST /api/admin/reset`, `GET /api/admin/stats`, `GET/DELETE /api/admin/documents/{id}`, `GET /api/health`

---

## Environment Variables

See `/app/backend/.env`:
```
MONGO_URL, DB_NAME, CORS_ORIGINS, JWT_SECRET_KEY
CHROMA_PERSIST_DIR, CHUNK_SIZE, CHUNK_OVERLAP, K_RESULTS
EMBED_MODEL, LLM_PROVIDER, EMERGENT_LLM_KEY, OPENAI_MODEL
PROFESSOR_CODE, PROFESSOR_EMAIL, PROFESSOR_PASSWORD, PROFESSOR_NAME
REDIS_URL, CELERY_BROKER_URL, CELERY_RESULT_BACKEND
```

---

## Completed Backlog (P0 + P1a)
- [x] Real OpenAI GPT generation ✅
- [x] SSE streaming chat ✅
- [x] JWT enforcement ✅
- [x] localStorage session persistence ✅
- [x] Conversation persistence ✅
- [x] Multi-tenant courses (RBAC, course-scoped retrieval) ✅
- [x] Professor seeding + registration via code ✅
- [x] Conversation sidebar + history UI ✅
- [x] Async ingestion pipeline (Redis + Celery) ✅
- [x] Job progress tracking (UI polling + MongoDB) ✅

## P1 Remaining
- [ ] Rate limiting per user/IP (P1b)

## P2 Backlog
- [ ] Observability (Prometheus + Grafana, structured JSON logging)
- [ ] Evaluation harness (golden test dataset, MRR/Hit@K metrics)
- [ ] Cloud deployment guide (docker-compose.prod.yml, runbooks)
- [ ] PDF viewer with highlights

## Refactoring Backlog
- [ ] Split `server.py` into modular routes (auth, ingest, query, admin, courses, conversations, jobs)
- [ ] Split `App.js` into components (AuthForm, ChatTab, UploadTab, AdminTab, ConversationSidebar, JobsList)
- [ ] Migrate to Qdrant for concurrent-write-safe vector store (allows Celery concurrency > 1)

---

## File References

### Backend
- `/app/backend/server.py` — FastAPI monolith (all routes)
- `/app/backend/celery_app.py` — Celery app config (Redis broker)
- `/app/backend/tasks/ingestion.py` — `process_ingestion_job` Celery task
- `/app/backend/models.py` — Pydantic models (includes IngestionJob)
- `/app/backend/auth.py` — JWT logic
- `/app/backend/database.py` — MongoDB motor connection (lazy init)
- `/app/backend/seed.py` — Professor seed script
- `/app/backend/rag/generator.py` — OpenAI GPT-5.2 via emergentintegrations
- `/app/backend/rag/retriever.py` — HybridRetriever (vector + BM25, course_id filter)
- `/app/backend/rag/vector_store.py` — ChromaDB with metadata filters
- `/app/backend/tests/test_pipeline.py` — 11 pipeline tests
- `/app/backend/tests/test_sprint3.py` — 20 Sprint 3 tests
- `/app/docs/ASYNC_INGESTION.md` — Pipeline architecture and runbook

### Frontend
- `/app/frontend/src/App.js` — React monolith (all UI)

### Infrastructure
- `/etc/supervisor/conf.d/supervisord_celery.conf` — Redis + Celery supervisor entries
- `/app/backend/pytest.ini` — asyncio_mode=auto

---

## Known Limitations
1. **Single Celery worker** (`--concurrency=1`) — avoids ChromaDB concurrent write conflicts
2. **Temp files in /tmp** — lost on pod restart; in-progress jobs may appear stuck after restart
3. **No job cancellation** — once queued, jobs cannot be cancelled
4. **No cross-tenant access control** — students see all courses (no enrollment system yet)
5. **Synchronous ingestion removed** — old blocking /ingest/upload replaced with async (may affect existing integrations that expected synchronous response)
