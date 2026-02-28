# Sprint Plan - ClassroomRAG SaaS Transformation

**Project**: ClassroomRAG → Production Multi-Tenant SaaS  
**Duration**: 8-10 Sprints (flexible, no time estimates)  
**Date**: December 2025

---

## Overview

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         PROJECT PHASES                                   │
├─────────────┬─────────────┬─────────────┬─────────────┬─────────────────┤
│  PHASE 1    │  PHASE 2    │  PHASE 3    │  PHASE 4    │    PHASE 5      │
│ Foundation  │Multi-Tenant │ Production  │ Quality &   │   Hardening     │
│             │             │ Pipeline    │ Observ.     │                 │
├─────────────┼─────────────┼─────────────┼─────────────┼─────────────────┤
│ Sprint 1-2  │ Sprint 3-4  │ Sprint 5-6  │ Sprint 7-8  │   Sprint 9-10   │
│             │             │             │             │                 │
│ - CI/CD     │ - Workspace │ - Celery    │ - Ollama    │ - Eval harness  │
│ - PostgreSQL│ - RBAC      │ - Progress  │ - Prometheus│ - Regression CI │
│ - JWT v2    │ - Qdrant    │ - Versioning│ - Grafana   │ - Cloud deploy  │
│ - Redis     │ - Course    │ - Reindex   │ - Chat hist │ - Security      │
│ - Docker    │   model     │             │ - Rate limit│                 │
└─────────────┴─────────────┴─────────────┴─────────────┴─────────────────┘
```

---

## Sprint 1: CI/CD & Infrastructure Foundation

### Goals
- Set up GitHub Actions CI pipeline
- Add PostgreSQL with Alembic migrations
- Enhance docker-compose for local development
- Add initial unit/integration test framework

### Issues

| Issue # | Title | Type | Priority |
|---------|-------|------|----------|
| #1 | Set up GitHub Actions CI workflow | Infra | P0 |
| #2 | Add PostgreSQL to docker-compose | Infra | P0 |
| #3 | Create Alembic migration setup | Infra | P0 |
| #4 | Add Redis to docker-compose | Infra | P0 |
| #5 | Create pytest infrastructure | Test | P0 |
| #6 | Add linting (ruff/black) to CI | DevEx | P1 |

### PRs

**PR #1: GitHub Actions CI Pipeline**
- Files: `.github/workflows/ci.yml`
- Description: Lint + unit tests on every push
- Tests: CI passes on clean checkout
- AC: Green checkmark on PR

**PR #2: PostgreSQL + Alembic Setup**
- Files: 
  - `docker-compose.yml` (add postgres service)
  - `backend/database.py` (SQLAlchemy setup)
  - `backend/alembic.ini`
  - `backend/migrations/`
- Description: Add PostgreSQL, configure SQLAlchemy async
- Tests: `alembic upgrade head` succeeds
- AC: Can connect to DB, run migrations

**PR #3: Redis + Test Framework**
- Files:
  - `docker-compose.yml` (add redis service)
  - `backend/tests/conftest.py`
  - `backend/tests/test_health.py`
- Description: Add Redis, pytest fixtures
- Tests: `pytest` runs successfully
- AC: CI runs tests, health check test passes

### Acceptance Criteria
- [ ] `docker-compose up` starts postgres, redis, api
- [ ] `alembic upgrade head` creates empty DB
- [ ] `pytest` runs and passes
- [ ] GitHub Actions CI runs on every push
- [ ] Linting passes on all Python files

### Test Plan
```bash
# Local test
docker-compose up -d postgres redis
alembic upgrade head
pytest backend/tests/ -v

# CI test
# Push to branch, verify green checkmark
```

---

## Sprint 2: Authentication & Core Models

### Goals
- Implement JWT with access + refresh tokens
- Create core PostgreSQL models (User, Workspace)
- Add user registration/login migrations
- Replace MongoDB user storage with PostgreSQL

### Issues

| Issue # | Title | Type | Priority |
|---------|-------|------|----------|
| #7 | Implement refresh token flow | Auth | P0 |
| #8 | Create User model + migration | Model | P0 |
| #9 | Create Workspace model + migration | Model | P0 |
| #10 | Add WorkspaceMember model | Model | P0 |
| #11 | Update auth endpoints for JWT v2 | API | P0 |
| #12 | Add token blacklist in Redis | Auth | P1 |

### PRs

**PR #4: JWT v2 with Refresh Tokens**
- Files:
  - `backend/auth/jwt_handler.py`
  - `backend/auth/dependencies.py`
  - `backend/models/user.py`
  - `migrations/001_create_users.py`
- Description: Access token (15min) + refresh token (7d)
- Tests: Login returns both tokens, refresh works
- AC: Full auth flow functional

**PR #5: Workspace Models**
- Files:
  - `backend/models/workspace.py`
  - `backend/models/workspace_member.py`
  - `migrations/002_create_workspaces.py`
- Description: Multi-tenant workspace structure
- Tests: Can create workspace, add members
- AC: CRUD operations work

**PR #6: Updated Auth Endpoints**
- Files:
  - `backend/routes/auth.py`
  - `backend/tests/test_auth.py`
- Description: `/login`, `/register`, `/refresh`, `/logout`
- Tests: All auth flows tested
- AC: All auth tests pass

### Acceptance Criteria
- [ ] Login returns access_token (15min) + refresh_token (7d)
- [ ] `/api/auth/refresh` issues new tokens
- [ ] `/api/auth/logout` invalidates refresh token
- [ ] User stored in PostgreSQL, not MongoDB
- [ ] Workspace and WorkspaceMember tables created

### Test Plan
```bash
# Auth flow test
curl -X POST localhost:8001/api/auth/register -d '...'
curl -X POST localhost:8001/api/auth/login -d '...'
# Store access_token, refresh_token
curl -X POST localhost:8001/api/auth/refresh -d '{"refresh_token": "..."}'
curl -X POST localhost:8001/api/auth/logout -H "Authorization: Bearer ..."
```

---

## Sprint 3: Multi-Tenancy - Courses & RBAC

### Goals
- Add Course and CourseEnrollment models
- Implement RBAC middleware
- Add workspace/course API endpoints
- Begin Qdrant migration (from ChromaDB)

### Issues

| Issue # | Title | Type | Priority |
|---------|-------|------|----------|
| #13 | Create Course model + migration | Model | P0 |
| #14 | Create CourseEnrollment model | Model | P0 |
| #15 | Implement RBAC middleware | Auth | P0 |
| #16 | Add workspace CRUD endpoints | API | P0 |
| #17 | Add course CRUD endpoints | API | P0 |
| #18 | Add Qdrant to docker-compose | Infra | P0 |

### PRs

**PR #7: Course Models**
- Files:
  - `backend/models/course.py`
  - `backend/models/enrollment.py`
  - `migrations/003_create_courses.py`
- Tests: Course CRUD works
- AC: Can create course in workspace

**PR #8: RBAC Middleware**
- Files:
  - `backend/auth/rbac.py`
  - `backend/auth/permissions.py`
- Description: Role checks (admin/instructor/student)
- Tests: Unauthorized returns 403
- AC: Role-based access enforced

**PR #9: Workspace & Course APIs**
- Files:
  - `backend/routes/workspaces.py`
  - `backend/routes/courses.py`
  - `backend/tests/test_workspaces.py`
- Tests: All CRUD operations tested
- AC: Can manage workspaces and courses

**PR #10: Qdrant Integration**
- Files:
  - `docker-compose.yml` (add qdrant)
  - `backend/rag/qdrant_store.py`
- Description: Replace ChromaDB with Qdrant
- Tests: Vector search works
- AC: Search returns results with payload filter

### Acceptance Criteria
- [ ] Workspace owners can create courses
- [ ] Instructors can upload to their courses
- [ ] Students can only query enrolled courses
- [ ] Qdrant running and accessible
- [ ] Vector search filters by course_id

### Test Plan
```bash
# RBAC test
# Create workspace as admin
# Add instructor to workspace
# Create course as instructor
# Try to create course as student (should fail 403)

# Qdrant test
curl http://localhost:6333/collections
```

---

## Sprint 4: Multi-Tenant Vector Store

### Goals
- Migrate vector storage to Qdrant with tenant isolation
- Update ingestion to include workspace_id/course_id
- Update retriever to filter by course
- Migrate existing ChromaDB data (if any)

### Issues

| Issue # | Title | Type | Priority |
|---------|-------|------|----------|
| #19 | Implement Qdrant vector store wrapper | RAG | P0 |
| #20 | Update ingestion with tenant metadata | RAG | P0 |
| #21 | Update retriever with course filter | RAG | P0 |
| #22 | Data migration script (Chroma → Qdrant) | Migration | P1 |
| #23 | Add document model to PostgreSQL | Model | P0 |

### PRs

**PR #11: Qdrant Vector Store**
- Files:
  - `backend/rag/qdrant_store.py` (full implementation)
  - `backend/rag/retriever.py` (update)
- Description: Full Qdrant integration with payload filters
- Tests: Search respects course_id filter
- AC: Tenant isolation verified

**PR #12: Document Model & Ingestion Update**
- Files:
  - `backend/models/document.py`
  - `migrations/004_create_documents.py`
  - `backend/routes/documents.py`
  - `backend/ingestion/` (update all parsers)
- Description: Documents in PostgreSQL, vectors in Qdrant
- Tests: Upload creates document + vectors
- AC: Full upload flow works

**PR #13: Updated Retriever**
- Files:
  - `backend/rag/retriever.py`
  - `backend/tests/test_retriever.py`
- Description: Hybrid retrieval with course filter
- Tests: Only returns chunks from target course
- AC: Cross-course data leak test fails

### Acceptance Criteria
- [ ] Vector search only returns chunks from specified course
- [ ] Document metadata stored in PostgreSQL
- [ ] Vectors stored in Qdrant with payload
- [ ] Existing functionality not broken

### Test Plan
```bash
# Isolation test
# Upload doc to Course A
# Upload doc to Course B
# Search in Course A - should NOT return Course B docs
# Search in Course B - should NOT return Course A docs
```

---

## Sprint 5: Background Job Queue

### Goals
- Set up Celery with Redis broker
- Implement async document ingestion
- Add job status tracking
- Add Flower monitoring

### Issues

| Issue # | Title | Type | Priority |
|---------|-------|------|----------|
| #24 | Set up Celery + Redis broker | Infra | P0 |
| #25 | Create ingestion Celery task | Task | P0 |
| #26 | Add IngestionJob model | Model | P0 |
| #27 | Implement job progress tracking | API | P0 |
| #28 | Add Flower to docker-compose | Monitoring | P1 |
| #29 | Implement retry with exponential backoff | Task | P1 |

### PRs

**PR #14: Celery Setup**
- Files:
  - `backend/celery_app.py`
  - `backend/tasks/__init__.py`
  - `docker-compose.yml` (add worker, flower)
  - `backend/requirements.txt` (add celery)
- Tests: Worker starts and accepts tasks
- AC: Celery worker running

**PR #15: Async Ingestion Task**
- Files:
  - `backend/tasks/ingestion.py`
  - `backend/models/job.py`
  - `migrations/005_create_jobs.py`
- Description: Document processing as Celery task
- Tests: Upload returns immediately, job completes async
- AC: Job status trackable

**PR #16: Job Progress API**
- Files:
  - `backend/routes/jobs.py`
  - `backend/tests/test_jobs.py`
- Description: `/api/jobs/{id}` returns progress
- Tests: Progress updates during processing
- AC: Frontend can poll for status

### Acceptance Criteria
- [ ] Upload returns immediately with job_id
- [ ] `/api/jobs/{id}` returns status + progress %
- [ ] Failed jobs are retried (max 3 times)
- [ ] Flower dashboard accessible at :5555
- [ ] Worker logs visible

### Test Plan
```bash
# Job flow test
curl -X POST localhost:8001/api/courses/.../documents/upload -F "file=@large.pdf"
# Returns {job_id: "..."}
curl localhost:8001/api/jobs/{job_id}
# Poll until status=succeeded
```

---

## Sprint 6: Document Versioning & Incremental Reindex

### Goals
- Implement document versioning (content hash)
- Add incremental re-indexing for changed documents
- Implement orphaned vector cleanup
- Add batch ingestion support

### Issues

| Issue # | Title | Type | Priority |
|---------|-------|------|----------|
| #30 | Add content_hash to documents | Model | P0 |
| #31 | Implement version detection on upload | Feature | P0 |
| #32 | Create reindex task | Task | P0 |
| #33 | Implement orphan vector cleanup | Task | P1 |
| #34 | Add batch upload endpoint | API | P2 |

### PRs

**PR #17: Document Versioning**
- Files:
  - `backend/models/document.py` (add content_hash, version)
  - `backend/routes/documents.py`
  - `backend/tasks/ingestion.py`
- Description: Detect if document changed via SHA-256 hash
- Tests: Re-upload same file doesn't reprocess
- AC: Version increments on change

**PR #18: Incremental Reindex**
- Files:
  - `backend/tasks/reindex.py`
  - `backend/routes/documents.py` (add reindex endpoint)
- Description: Delete old vectors, re-add new ones
- Tests: Reindex updates vector store
- AC: Old vectors removed, new ones added

**PR #19: Cleanup Task**
- Files:
  - `backend/tasks/cleanup.py`
  - `backend/routes/admin.py`
- Description: Remove vectors for deleted documents
- Tests: Orphan vectors cleaned up
- AC: No orphan vectors after cleanup

### Acceptance Criteria
- [ ] Uploading identical file is no-op
- [ ] Uploading changed file increments version
- [ ] Reindex removes old vectors, adds new
- [ ] Cleanup task removes orphaned vectors
- [ ] Document history trackable

### Test Plan
```bash
# Version test
curl -X POST .../upload -F "file=@lecture.pdf"  # v1
curl -X POST .../upload -F "file=@lecture.pdf"  # same, no reprocess
# Modify lecture.pdf
curl -X POST .../upload -F "file=@lecture.pdf"  # v2, reprocesses
```

---

## Sprint 7: LLM Integration & Chat

### Goals
- Integrate Ollama for real LLM generation
- Implement conversation persistence
- Add confidence scoring and safe fallbacks
- Improve prompt engineering

### Issues

| Issue # | Title | Type | Priority |
|---------|-------|------|----------|
| #35 | Add Ollama to docker-compose | Infra | P0 |
| #36 | Implement Ollama generator | RAG | P0 |
| #37 | Create Conversation/Message models | Model | P0 |
| #38 | Implement confidence scoring | RAG | P0 |
| #39 | Add safe fallback responses | RAG | P1 |
| #40 | Add conversation API endpoints | API | P0 |

### PRs

**PR #20: Ollama Integration**
- Files:
  - `docker-compose.yml` (add ollama)
  - `backend/rag/ollama_generator.py`
  - `backend/rag/generator.py` (replace mock)
- Description: Real LLM responses via Ollama
- Tests: Generates coherent answers
- AC: No more mock responses

**PR #21: Conversation Persistence**
- Files:
  - `backend/models/conversation.py`
  - `backend/models/message.py`
  - `migrations/006_create_conversations.py`
  - `backend/routes/chat.py`
- Description: Store chat history per user/course
- Tests: Messages persist across sessions
- AC: Chat history retrievable

**PR #22: Confidence & Fallbacks**
- Files:
  - `backend/rag/confidence.py`
  - `backend/rag/generator.py`
- Description: Score answer confidence, fallback if low
- Tests: Low-confidence triggers fallback
- AC: "I don't have enough information" when appropriate

### Acceptance Criteria
- [ ] Ollama generates real responses
- [ ] Chat history persisted per conversation
- [ ] Confidence score calculated for each answer
- [ ] Low confidence returns fallback message
- [ ] No fabricated citations

### Test Plan
```bash
# Ollama test
curl http://localhost:11434/api/tags  # List models
curl -X POST localhost:8001/api/courses/.../chat -d '{"message": "What is binary search?"}'
# Should get coherent response with citations
```

---

## Sprint 8: Observability & Rate Limiting

### Goals
- Add Prometheus metrics collection
- Set up Grafana dashboards
- Implement rate limiting (per user/IP)
- Add structured logging with OpenTelemetry

### Issues

| Issue # | Title | Type | Priority |
|---------|-------|------|----------|
| #41 | Add Prometheus to docker-compose | Monitoring | P0 |
| #42 | Add Grafana with dashboards | Monitoring | P0 |
| #43 | Implement rate limiting middleware | Security | P0 |
| #44 | Add structured logging | Observability | P1 |
| #45 | Add OpenTelemetry tracing | Observability | P2 |
| #46 | Create operations runbook | Docs | P1 |

### PRs

**PR #23: Prometheus + Grafana**
- Files:
  - `docker-compose.yml` (add prometheus, grafana)
  - `prometheus/prometheus.yml`
  - `grafana/dashboards/*.json`
  - `backend/middleware/metrics.py`
- Description: Metrics collection and visualization
- Tests: Dashboard shows data
- AC: Can see request latency, error rates

**PR #24: Rate Limiting**
- Files:
  - `backend/middleware/rate_limit.py`
  - `backend/routes/` (apply middleware)
- Description: Redis-based rate limiting
- Tests: 429 returned when limit exceeded
- AC: Configurable per-endpoint limits

**PR #25: Logging & Tracing**
- Files:
  - `backend/logging_config.py`
  - `backend/middleware/tracing.py`
- Description: Structured JSON logs, trace IDs
- Tests: Logs have trace_id, structured format
- AC: Can trace request through system

### Acceptance Criteria
- [ ] Grafana dashboard shows API metrics
- [ ] Rate limiting returns 429 when exceeded
- [ ] Logs are structured JSON
- [ ] Request trace IDs propagated
- [ ] Runbook documents common operations

### Test Plan
```bash
# Metrics test
curl localhost:9090/api/v1/query?query=http_requests_total
curl localhost:3001  # Grafana dashboard

# Rate limit test
for i in {1..100}; do curl localhost:8001/api/ask ...; done
# Should see 429 after limit
```

---

## Sprint 9: Evaluation Harness

### Goals
- Create golden test dataset (Q/A pairs)
- Build evaluation scripts
- Add retrieval quality metrics
- Integrate evaluation into CI

### Issues

| Issue # | Title | Type | Priority |
|---------|-------|------|----------|
| #47 | Create golden test dataset | Eval | P0 |
| #48 | Implement retrieval metrics (MRR, Hit@K) | Eval | P0 |
| #49 | Implement answer faithfulness check | Eval | P0 |
| #50 | Create evaluation runner script | Eval | P0 |
| #51 | Add evaluation to CI pipeline | CI | P1 |
| #52 | Create evaluation report format | Docs | P1 |

### PRs

**PR #26: Golden Test Dataset**
- Files:
  - `eval/golden_dataset.json`
  - `eval/sample_docs/`
- Description: 20-30 Q/A pairs with expected sources
- Tests: Dataset validates against schema
- AC: Covers various question types

**PR #27: Evaluation Metrics**
- Files:
  - `eval/metrics.py`
  - `eval/retrieval_eval.py`
  - `eval/faithfulness_eval.py`
- Description: MRR, Hit@K, citation grounding
- Tests: Metrics calculate correctly
- AC: Baseline scores established

**PR #28: Evaluation Runner**
- Files:
  - `eval/runner.py`
  - `eval/report.py`
  - `.github/workflows/eval.yml`
- Description: Run eval, generate report, fail if regression
- Tests: CI runs eval on schedule
- AC: Regression detection working

### Acceptance Criteria
- [ ] Golden dataset has 20+ Q/A pairs
- [ ] Retrieval MRR and Hit@5 calculated
- [ ] Answer faithfulness scored
- [ ] CI fails if metrics drop below threshold
- [ ] Evaluation report generated

### Test Plan
```bash
# Eval run
python eval/runner.py --dataset eval/golden_dataset.json
# Output: eval_report.json with scores
```

---

## Sprint 10: Cloud Deployment & Security

### Goals
- Create production docker-compose
- Document cloud deployment process
- Security audit and hardening
- Create CHANGELOG and release tags

### Issues

| Issue # | Title | Type | Priority |
|---------|-------|------|----------|
| #53 | Create docker-compose.prod.yml | Deploy | P0 |
| #54 | Write deployment runbook | Docs | P0 |
| #55 | Security audit checklist | Security | P0 |
| #56 | Implement secret management | Security | P0 |
| #57 | Create CHANGELOG.md | Docs | P1 |
| #58 | Add release tagging process | Process | P1 |

### PRs

**PR #29: Production Compose**
- Files:
  - `docker-compose.prod.yml`
  - `nginx/nginx.conf`
  - `.env.example`
- Description: Production-ready deployment config
- Tests: Can deploy to fresh VM
- AC: All services start in prod mode

**PR #30: Deployment Documentation**
- Files:
  - `docs/deployment.md`
  - `docs/runbook.md`
  - `docs/security-checklist.md`
- Description: Step-by-step cloud deployment
- Tests: Documentation accurate
- AC: Can deploy following docs

**PR #31: Release Process**
- Files:
  - `CHANGELOG.md`
  - `.github/workflows/release.yml`
- Description: Semantic versioning, release notes
- Tests: Release workflow runs
- AC: v1.0.0 tag created

### Acceptance Criteria
- [ ] Can deploy to cloud VM using docs
- [ ] All secrets in env vars, not code
- [ ] HTTPS configured with certbot
- [ ] Security checklist completed
- [ ] CHANGELOG documents all changes
- [ ] v1.0.0 release tagged

### Test Plan
```bash
# Deployment test on fresh VM
git clone repo
cp .env.example .env
# Edit .env with secrets
docker-compose -f docker-compose.prod.yml up -d
# Test all endpoints via HTTPS
```

---

## Milestone Summary

| Milestone | Sprints | Key Deliverables |
|-----------|---------|------------------|
| M1: Foundation | 1-2 | CI/CD, PostgreSQL, JWT v2 |
| M2: Multi-Tenant | 3-4 | Workspaces, Courses, RBAC, Qdrant |
| M3: Production Pipeline | 5-6 | Celery jobs, versioning, reindex |
| M4: Quality | 7-8 | Ollama LLM, observability, rate limiting |
| M5: Hardening | 9-10 | Evaluation, deployment, security |

---

## Release Tags

| Version | Description |
|---------|-------------|
| v0.1.0 | Current state (mock LLM, single tenant) |
| v0.2.0 | After Sprint 2 (JWT v2, PostgreSQL) |
| v0.3.0 | After Sprint 4 (Multi-tenant, Qdrant) |
| v0.4.0 | After Sprint 6 (Background jobs, versioning) |
| v0.5.0 | After Sprint 8 (Ollama, observability) |
| v1.0.0 | After Sprint 10 (Production ready) |

---

**END OF SPRINT PLAN**
