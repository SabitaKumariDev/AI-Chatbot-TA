# ClassroomRAG - Product Requirements Document

**Version**: 8.0 (P7 Student Enrollment Complete)
**Last Updated**: April 2026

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
- **Vector DB**: ChromaDB — **one collection per course** (`c_{course_id}`), workspace context in collection metadata
- **Task Queue**: Celery + Redis (broker=redis://localhost:6379/0)
- **LLM**: OpenAI GPT-5.2 via Emergent LLM Key proxy (`emergentintegrations`)
- **Auth**: JWT (24h tokens), persisted in `localStorage`
- **Frontend**: React (monolithic App.js, to be split in future)

---

## Key DB Schema

- `users`: {id, email, full_name, role, hashed_password, created_at}
- `workspaces`: {id, name, description, owner_id, created_at}
- `courses`: {id, name, code, description, workspace_id, instructor_id, created_at}
- `enrollments`: {id, student_email, course_id, enrolled_at, enrolled_by} **NEW**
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
- Multi-tenant ChromaDB filtering by course_id (OLD: single collection + metadata filters)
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

### v0.8.0 — P2 Observability (June 2026)
- **Structured JSON logging**: every log line is a single JSON object with `timestamp`, `level`, `logger`, `message`, `request_id`, plus context fields; replaces `logging.basicConfig`.
- **JsonFormatter** in `observability/logging_config.py` — sensitive-data-safe, injects request_id from contextvars.
- **RequestTracingMiddleware** in `observability/middleware.py` — pure ASGI (streaming-safe), assigns `X-Request-ID` per request, propagates via contextvars, injects into response headers.
- **Prometheus metrics endpoint** `GET /api/metrics` — returns in-process `prometheus_client` metrics + MongoDB-derived ingestion/query stats.
- **RAG metrics**: `classrag_rag_queries_total`, `classrag_rag_retrieval_duration_seconds`, `classrag_rag_generation_duration_seconds`, `classrag_rag_total_duration_seconds`, `classrag_rag_chunks_retrieved`, `classrag_rag_fallback_total`.
- **HTTP metrics**: `classrag_http_requests_total`, `classrag_http_request_duration_seconds`, `classrag_http_errors_total`.
- **Rate limit metric**: `classrag_rate_limit_hits_total` with `endpoint_class` + `scope` (ip/user) labels.
- **Ingestion metrics**: stage-level timing (`stage_times_ms`, `duration_ms`) stored in job docs and surfaced via MongoDB aggregation at scrape time.
- **Request ID propagation to Celery**: `request_id` stored in job MongoDB document at enqueue time, read by worker for log correlation.
- **30/30 new observability tests pass**, 20/20 sprint3 regression tests pass.
- New files: `observability/__init__.py`, `observability/context.py`, `observability/logging_config.py`, `observability/metrics.py`, `observability/middleware.py`, `tests/test_observability.py`, `memory/OBSERVABILITY.md`.
- Updated: `server.py`, `rate_limiter.py`, `tasks/ingestion.py`, `tests/conftest.py` (loads frontend .env).

### v0.7.0 — P1b: Per-Course ChromaDB Isolation (April 2026)
- **True vector isolation**: each course gets its own ChromaDB collection `c_{course_id}`
- **Workspace-aware**: workspace_id stored in collection metadata; courses lookup workspace on ingestion
- **Fail-safe retrieval**: queries without course_id return [] (no global scope leakage)
- **Course access control**: professors can only query/retrieve from their own courses (403 for cross-user)
- **Per-document delete**: `delete_document_chunks(course_id, doc_id)` removes vectors from collection
- **Fresh client per search**: VectorStore creates a new PersistentClient per search call (avoids multi-process stale state between Celery worker and backend server)
- **Frontend bug fix 1**: `startPolling` stale closure — fixed via `tokenRef.current` pattern
- **Frontend bug fix 2**: upload error toast — client-side extension validation + single-read response body
- **Backend bug fix**: HTTPException (403) in access check was swallowed by generic except; fixed with `except HTTPException: raise` guard
- 10 isolation tests (test_isolation.py): per-course isolation + cross-user RBAC — all passing
- Total test suite: 41/41 tests pass (20 sprint3 + 11 pipeline + 10 isolation)

---

## API Endpoints

### Auth
- `POST /api/auth/register` — role set by professor_code (optional)
- `POST /api/auth/login` → `{access_token, user}`
- `GET /api/auth/me`

### Ingestion (async)
- `POST /api/ingest/upload` (file + optional course_id) → `{job_id, status="queued"}`
- `POST /api/ingest/web` (url + optional course_id) → `{job_id, status="queued"}`

### Ingestion Job Tracking
- `GET /api/jobs/{job_id}` — single job status (user-scoped)
- `GET /api/jobs?limit=20&course_id=...` — list user's jobs

### Query
- `POST /api/ask` — blocking JSON response (requires course_id for results)
- `POST /api/ask/stream` — SSE streaming with conversation persistence

### Multi-Tenant
- `POST/GET /api/workspaces`
- `POST/GET/DELETE /api/courses`
- `POST /api/courses/{course_id}/enroll` — Professor enrolls student (NEW)
- `DELETE /api/courses/{course_id}/enroll/{student_email}` — Professor removes student (NEW)
- `GET /api/courses/{course_id}/students` — List enrolled students (NEW)
- `GET /api/students` — List all students for enrollment UI (NEW)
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

## Completed Backlog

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
- [x] Per-course ChromaDB collection isolation (P1b) ✅
- [x] Course-level access control (professors own their courses) ✅
- [x] Fail-safe retrieval (no global scope queries) ✅
- [x] Per-document vector deletion ✅
- [x] Frontend stale closure fix (polling tokenRef) ✅
- [x] Frontend error toast fix (single response body read) ✅

## P1 Remaining
- [x] Rate limiting per user/IP ✅

### v0.9.0 — P3 Evaluation Harness (Feb 2026)
- **Golden dataset**: 10-example JSON dataset covering factual, multi_chunk, citation, no_answer, and isolation categories.
- **Dataset format**: JSON with Pydantic schema validation in `eval/dataset.py`.
- **Fixture seeder**: `eval/seed_eval_data.py` idempotently creates eval workspace+courses, ingests 4 fixture .txt files (ml_fundamentals, neural_networks, model_evaluation, history_of_computing) into ChromaDB+MongoDB.
- **Retrieval metrics** (`eval/metrics.py`): Hit@1, Hit@K, MRR, source recall, isolation pass — pure functions, independently testable.
- **Answer quality** (`eval/answer_eval.py`): keyword coverage (fraction of expected_answer_points found), no-answer accuracy, citation presence, fallback detection. Optional LLM faithfulness judge (disabled by default).
- **Regression framework** (`eval/regression.py`): save/load/list baselines as JSON; compare current run vs baseline with configurable thresholds; non-zero exit code for CI gates.
- **Reporter** (`eval/reporter.py`): JSON + Markdown reports with summary metrics, per-example pass/fail table, failure analysis, regression section.
- **Runner** (`eval/runner.py`): Async orchestrator; state-safe (no singleton mutation); `retrieval_only` passes `generator=None` to `run_single()` without touching `self.generator`.
- **CLI** (`eval/cli.py`): `seed`, `run`, `retrieval`, `compare`, `baseline list/save` commands.
- **REST API** (`routes/eval_routes.py`): `POST /api/eval/seed`, `GET /api/eval/dataset`, `POST /api/eval/run`, `GET/POST /api/eval/baselines/{name}`, `POST /api/eval/compare`.
- **Baseline saved**: `v1_retrieval_only` — MRR=1.0, Hit@5=1.0 against seeded fixture data.
- **84/84 unit tests pass** (`tests/test_eval.py`).
- New files: `eval/__init__.py`, `eval/dataset.py`, `eval/metrics.py`, `eval/answer_eval.py`, `eval/regression.py`, `eval/reporter.py`, `eval/runner.py`, `eval/cli.py`, `eval/seed_eval_data.py`, `eval/data/golden_dataset.json`, `eval/data/fixtures/*.txt`, `routes/eval_routes.py`, `tests/test_eval.py`, `memory/EVALUATION.md`.

### v1.0.0 — P4 Cloud Deployment (Jan 2026)
- **Production Docker Compose**: `docker-compose.prod.yml` with all services (backend, frontend, MongoDB, Redis, Celery worker, optional Prometheus)
- **Dockerfiles**: Separate Dockerfiles for backend, frontend, and Celery worker with health checks and optimized builds
- **Environment configuration**: `.env.prod.example` template with comprehensive variable documentation and production checklist
- **Enhanced health checks**: Three-tier health endpoints in server.py:
  - `/api/health/live` — Liveness probe (process alive check)
  - `/api/health/ready` — Readiness probe (all dependencies validated: MongoDB, Redis, ChromaDB, Celery)
  - `/api/health` — Basic health (backward compatibility)
- **Operational scripts** (`/app/scripts/`):
  - `deploy.sh` — First-time deployment with health check waits and database seeding
  - `restart.sh` — Service restart (all or specific service)
  - `logs.sh` — Log viewer with follow mode
  - `health-check.sh` — Comprehensive health check for all services
  - `backup.sh` — Automated backup (MongoDB + ChromaDB) with 7-day retention
  - `restore.sh` — Disaster recovery restore (full or selective)
- **Monitoring**: Prometheus integration with metrics scraping configuration (`prometheus.yml`)
- **Persistence**: Docker volumes for MongoDB data, ChromaDB vectors, Redis cache, logs, and temp uploads
- **Security**: Production-ready configuration with authentication, CORS, rate limiting, secrets management
- **Documentation**:
  - `DEPLOYMENT_PRODUCTION.md` — Complete 1000+ line deployment guide covering architecture, setup, health checks, persistence, operations, security, monitoring, backup/restore, troubleshooting, scaling, and known limitations
  - `scripts/README.md` — Quick reference for operational scripts
  - `VALIDATION.md` — Comprehensive validation and testing guide
  - Updated `DEPLOYMENT.md` — Added reference to production guide
- New files: `docker-compose.prod.yml`, `.env.prod.example`, `prometheus.yml`, `Dockerfile.backend`, `Dockerfile.frontend`, `Dockerfile.celery`, `scripts/deploy.sh`, `scripts/restart.sh`, `scripts/logs.sh`, `scripts/health-check.sh`, `scripts/backup.sh`, `scripts/restore.sh`, `DEPLOYMENT_PRODUCTION.md`, `scripts/README.md`, `VALIDATION.md`
- Updated files: `server.py` (enhanced health endpoints), `DEPLOYMENT.md` (added production reference)

### v1.1.0 — P5 CI Quality Gate (Jan 2026)
- **Automated regression testing**: GitHub Actions workflow runs retrieval evaluation on every RAG code change
- **Baseline comparison**: Compares current run against `v1_retrieval_only` baseline (MRR=1.0, Hit@5=1.0)
- **Non-zero exit code**: CLI exits with code 1 if regression exceeds thresholds (fails CI build)
- **Configurable thresholds** (`backend/eval/ci_config.yml`):
  - MRR, Hit@K, source recall: 5% drop tolerance
  - Isolation: 2% drop tolerance (CRITICAL)
  - No-answer accuracy: 10% drop tolerance (noisier metric)
- **Fast execution**: ~2-3 minutes per run (retrieval-only, no LLM calls)
- **Deterministic**: Seeded dataset + fixture documents ensure consistent results
- **CI artifacts**: JSON and Markdown reports uploaded with 30-day retention
- **PR comments**: Auto-posts regression summary to pull requests on failure
- **Local testing**: Developers can run `python -m eval.cli retrieval --baseline v1_retrieval_only` before pushing
- **Baseline updates**: CLI command to save new baseline after intentional improvements
- **Workflow triggers**:
  - Pull requests affecting `backend/rag/`, `backend/eval/`, `backend/tasks/`
  - Pushes to `main` and `develop` branches
  - Manual workflow dispatch with custom baseline selection
- **Documentation**:
  - `CI_QUALITY_GATE.md` — Complete CI integration guide (setup, usage, troubleshooting)
  - `CI_QUICK_START.md` — Developer quick reference (run locally, fix regressions, update baseline)
  - `backend/eval/ci_config.yml` — Configuration reference with threshold documentation
- New files: `.github/workflows/eval-quality-gate.yml`, `CI_QUALITY_GATE.md`, `CI_QUICK_START.md`, `backend/eval/ci_config.yml`
- Updated files: `eval/cli.py` (added exit code on regression), `memory/PRD.md` (P5 complete)

### v1.2.0 — P6 Retrieval Quality Upgrades (Jan 2026)
- **Cross-encoder reranking**: MS MARCO MiniLM-L-6-v2 model for improved semantic matching
- **Query expansion**: Multi-query generation with keyword extraction and question reformulation
- **Weighted hybrid fusion**: Configurable vector/BM25 weighting (default: 60/40 split)
- **Enhanced citation metadata**:
  - PDFs: page-level citations (page_number field)
  - Web content: section-level citations (heading, section, paragraph_index)
- **Configuration flags** (all features optional via .env):
  - `ENABLE_RERANKING`: Toggle cross-encoder reranking
  - `ENABLE_QUERY_EXPANSION`: Toggle query expansion
  - `VECTOR_WEIGHT`, `BM25_WEIGHT`: Tune hybrid retrieval balance
  - `RERANK_MODEL`: Specify reranking model
  - `QUERY_EXPANSION_COUNT`: Number of query variants
- **Metrics improvement**:
  - Source recall: 0.95 → 1.00 (+5% improvement)
  - All retrieval metrics maintained (MRR=1.0, Hit@5=1.0)
  - Isolation maintained at 100%
- **Production modes**:
  - Low-latency mode (default): Reranking disabled, ~40ms per query
  - Balanced mode: Query expansion only, tuned weights
  - High-quality mode: All features enabled, ~500ms per query
- **Latency trade-offs documented**: Reranking adds ~450ms overhead (CPU), mitigatable with GPU
- New files: `rag/reranker.py`, `rag/query_expander.py`, `P6_RETRIEVAL_UPGRADES_SUMMARY.md`
- Updated files: `rag/retriever.py` (+95 lines), `.env` (+7 config flags)

- [x] Observability (Prometheus + structured JSON logging) ✅
- [x] Evaluation harness (golden test dataset, MRR/Hit@K metrics) ✅
- [x] Cloud deployment guide (docker-compose.prod.yml, runbooks, operational scripts) ✅
- [x] CI quality gate (GitHub Actions, automated regression testing) ✅
- [x] Retrieval quality upgrades (reranking, query expansion, weighted fusion, enhanced citations) ✅
- [x] Student enrollment & course access control (P7) ✅
- [ ] PDF viewer with highlights (P1)

## v1.3.0 — P7 Student Enrollment & Course Access Control (April 2026)
- **Enrollment model**: New `enrollments` MongoDB collection linking students to courses
- **API endpoints**:
  - `POST /api/courses/{course_id}/enroll` — Professor enrolls a student in a course
  - `DELETE /api/courses/{course_id}/enroll/{student_email}` — Professor removes a student from a course
  - `GET /api/courses/{course_id}/students` — List all students enrolled in a course (with details)
  - `GET /api/students` — List all students in the system (for enrollment dropdown)
- **Access control enforcement**:
  - Students: Only see enrolled courses in `GET /api/courses` (database-level filtering)
  - Students: Can only query enrolled courses via `POST /api/ask` (403 for non-enrolled)
  - Students: Cannot upload documents to any course (403 for ingestion endpoints)
  - Professors: Can only manage enrollments for their own courses (403 for cross-professor access)
- **Retrieval safety**: ChromaDB queries rejected with 403 if student is not enrolled in the course
- **Ingestion safety**: Students cannot use `POST /api/ingest/upload` or `POST /api/ingest/web` for any course
- **Cascade delete**: Deleting a course also deletes all its enrollments
- **Frontend UI** (`App.js` Admin tab):
  - Each course has a "Manage Enrollment" button
  - Expandable enrollment panel with:
    - Email input field to enroll a student
    - List of enrolled students with names, emails, and remove buttons
    - Student count badge
    - Scrollable list (max height constraint)
  - Success/error toasts for enrollment actions
- **Migration script** (`migrate_enrollments.py`):
  - One-time script to auto-enroll all existing students in all existing courses
  - Interactive with confirmation prompt
  - Safe: checks for duplicates before inserting
- **Testing**:
  - 14 new automated tests in `tests/test_enrollment.py`:
    - Enrollment CRUD operations (enroll, unenroll, list, duplicates, nonexistent users)
    - Access control enforcement (course listing, query restriction, upload restriction)
    - Professor isolation (cannot manage other professor's courses)
    - Data persistence (cascade delete verification)
  - Manual verification via curl (student enrollment flow, access control, upload restrictions)
- **Security guarantees**:
  - Database-level filtering (no client-side-only access control)
  - Fail-safe: students cannot access non-enrolled courses even if course_id is passed manually
  - Professor isolation: Prof A cannot enroll students into Prof B's courses
  - No data leakage: course listing and retrieval results are fully isolated
- New files: `backend/migrate_enrollments.py`, `backend/tests/test_enrollment.py`, `ENROLLMENT_IMPLEMENTATION.md`
- Updated files: `backend/models.py` (+Enrollment model), `backend/server.py` (+5 endpoints, updated access control in 6 endpoints), `frontend/src/App.js` (+enrollment management UI)
- Documentation: `ENROLLMENT_IMPLEMENTATION.md` — Complete implementation guide with API reference, testing results, migration strategy, deployment notes, and rollback plan

## Refactoring Backlog
- [ ] Split `server.py` into modular routes (auth, ingest, query, admin, courses, conversations, jobs)
- [ ] Split `App.js` into components (AuthForm, ChatTab, UploadTab, AdminTab, ConversationSidebar, JobsList)
- [ ] Migrate to Qdrant for concurrent-write-safe vector store (allows Celery concurrency > 1)
- [ ] Migrate to chromadb.HttpClient + standalone ChromaDB server (removes fresh-client-per-search workaround)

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
- `/app/backend/rag/retriever.py` — HybridRetriever (vector + BM25, course_id filter, workspace_id)
- `/app/backend/rag/vector_store.py` — MultiTenant ChromaDB (per-course collections, fresh client per search)
- `/app/backend/tests/test_pipeline.py` — 11 pipeline tests
- `/app/backend/tests/test_sprint3.py` — 20 Sprint 3 tests
- `/app/backend/tests/test_isolation.py` — 10 isolation/RBAC tests (NEW)

### Frontend
- `/app/frontend/src/App.js` — React monolith (all UI)

### Infrastructure
- `/etc/supervisor/conf.d/supervisord_celery.conf` — Redis + Celery supervisor entries

---

## Known Limitations
1. **Single Celery worker** (`--concurrency=1`) — avoids ChromaDB concurrent write conflicts
2. **Fresh PersistentClient per search** — workaround for multi-process ChromaDB state; small latency cost (~5ms per query)
3. **Temp files in /tmp** — lost on pod restart; in-progress jobs may appear stuck after restart
4. **No job cancellation** — once queued, jobs cannot be cancelled
5. **Students see all courses** — no enrollment system yet (professors own/restrict courses, students can query any)
6. **General collection** — documents uploaded without course_id go to 'general' collection; NOT queryable via /ask (fail-safe)
logic
- `/app/backend/database.py` — MongoDB motor connection (lazy init)
- `/app/backend/seed.py` — Professor seed script
- `/app/backend/rag/generator.py` — OpenAI GPT-5.2 via emergentintegrations
- `/app/backend/rag/retriever.py` — HybridRetriever (vector + BM25, course_id filter, workspace_id)
- `/app/backend/rag/vector_store.py` — MultiTenant ChromaDB (per-course collections, fresh client per search)
- `/app/backend/tests/test_pipeline.py` — 11 pipeline tests
- `/app/backend/tests/test_sprint3.py` — 20 Sprint 3 tests
- `/app/backend/tests/test_isolation.py` — 10 isolation/RBAC tests (NEW)

### Frontend
- `/app/frontend/src/App.js` — React monolith (all UI)

### Infrastructure
- `/etc/supervisor/conf.d/supervisord_celery.conf` — Redis + Celery supervisor entries

---

## Known Limitations
1. **Single Celery worker** (`--concurrency=1`) — avoids ChromaDB concurrent write conflicts
2. **Fresh PersistentClient per search** — workaround for multi-process ChromaDB state; small latency cost (~5ms per query)
3. **Temp files in /tmp** — lost on pod restart; in-progress jobs may appear stuck after restart
4. **No job cancellation** — once queued, jobs cannot be cancelled
5. **Students see all courses** — no enrollment system yet (professors own/restrict courses, students can query any)
6. **General collection** — documents uploaded without course_id go to 'general' collection; NOT queryable via /ask (fail-safe)
