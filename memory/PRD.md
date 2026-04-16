# ClassroomRAG - Product Requirements Document

**Version**: 2.0 (SaaS Transformation)  
**Last Updated**: December 2025  
**Status**: Phase 0 Planning Complete

---

## Original Problem Statement

Build a free-to-use classroom RAG (Retrieval-Augmented Generation) chatbot that can:
- Read and reason over course materials (PDFs, websites, DOCX, PPTX, TXT)
- Answer student questions with exact citations
- Run entirely on free local or cloud resources (no paid API keys)
- Support multiple concurrent users (10-20 students)

---

## Transformation Scope

Transform the existing ClassroomRAG into a **production-grade, multi-tenant SaaS RAG/Agent system** with:

### A) SaaS / Multi-User Productization
- JWT authentication with access + refresh tokens
- Multi-tenant workspace isolation
- Role-based access control (admin/instructor/student)
- User/workspace/course management UI and API

### B) Production Ingestion Pipeline
- Background job queue (Celery + Redis)
- Job progress tracking with status updates
- Retry logic with exponential backoff
- Document versioning + incremental re-indexing
- Support for PDF, HTML, DOCX, TXT, web URLs

### C) Retrieval Quality Improvements
- Hybrid retrieval (vector + BM25) with tuning
- Query rewriting / multi-query expansion
- Improved citations (page-level, section-level)
- Reranking for better context quality

### D) Persistence, Reliability, and Monitoring
- Conversation persistence (chat history)
- Structured logging + OpenTelemetry tracing
- Prometheus + Grafana monitoring
- Rate limiting per user/IP
- Safe fallbacks for low-confidence answers

### E) Evaluation, Reporting, Deployment
- Golden test dataset with Q/A pairs
- Retrieval relevance metrics (MRR, Hit@K)
- Answer faithfulness checks
- Regression testing in CI
- Cloud deployment documentation

---

## Technical Architecture

See: `/docs/TARGET_ARCHITECTURE.md`

### Key Technology Choices
- **Backend**: FastAPI (existing)
- **Database**: PostgreSQL + Alembic migrations (new)
- **Vector DB**: Qdrant with payload filters (replacing ChromaDB)
- **Job Queue**: Celery + Redis
- **LLM**: Ollama (local, replacing mock)
- **Monitoring**: Prometheus + Grafana
- **Auth**: JWT access + refresh tokens

---

## Database Schema

See: `/docs/DATABASE_SCHEMA.md`

### Core Tables
- `users` - User accounts with global roles
- `workspaces` - Tenant isolation units
- `workspace_members` - User-workspace relationships with roles
- `courses` - Courses within workspaces
- `course_enrollments` - User-course relationships
- `documents` - Document metadata with versioning
- `ingestion_jobs` - Background job tracking
- `conversations` - Chat sessions
- `messages` - Chat messages with citations
- `query_logs` - Analytics and debugging

---

## Architecture Decisions

See: `/docs/adr/`

### ADR-0001: Multi-Tenancy Strategy
**Decision**: Single Qdrant collection with payload filters (workspace_id, course_id)
- Simpler operations than per-tenant collections
- Qdrant filtering is highly optimized
- Allows cross-course search if needed

### ADR-0002: Job Queue Choice
**Decision**: Celery + Redis
- Industry standard, battle-tested
- Rich monitoring (Flower)
- Built-in retry strategies

### ADR-0003: Citation Strategy
**Decision**: Rich metadata capture + clickable citations
- Page-level for PDFs
- Section-level for web pages
- Consistent format across source types

---

## Sprint Plan

See: `/docs/SPRINT_PLAN.md`

### Phase 1: Foundation (Sprints 1-2)
- CI/CD pipeline
- PostgreSQL + migrations
- JWT v2 with refresh tokens
- Redis for rate limiting

### Phase 2: Multi-Tenancy (Sprints 3-4)
- Workspace/Course models
- RBAC middleware
- Qdrant integration
- Tenant-isolated vector search

### Phase 3: Production Pipeline (Sprints 5-6)
- Celery background jobs
- Job progress tracking
- Document versioning
- Incremental re-indexing

### Phase 4: Quality & Observability (Sprints 7-8)
- Ollama LLM integration
- Conversation persistence
- Prometheus + Grafana
- Rate limiting

### Phase 5: Hardening (Sprints 9-10)
- Evaluation harness
- Regression testing in CI
- Cloud deployment docs
- Security audit

---

## What's Been Implemented

### v0.1.0 (Baseline)
- [x] FastAPI server with REST endpoints
- [x] JWT authentication (basic, single token)
- [x] MongoDB for metadata storage
- [x] ChromaDB for vector storage
- [x] Document ingestion (PDF, DOCX, PPTX, TXT, Web)
- [x] Hybrid retrieval (vector + BM25)

### v0.3.0 (SSE Streaming Chat — Sprint 1 complete)
**Date: April 2026**
- [x] **POST /api/ask/stream** — new streaming endpoint using `StreamingResponse` + SSE
  - Delta events `{"delta": "..."}` stream tokens in real-time via `litellm.acompletion(stream=True)`
  - Terminal event `{"done": true, "citations": [...], "sources_used": N, "tokens_used": N}`
  - Query logged via `BackgroundTasks` after stream completes
  - Correct Emergent proxy routing (mirrors emergentintegrations internal config)
- [x] **MockLLMGenerator.stream_answer** — word-by-word simulation for offline/test mode
- [x] **Frontend streaming UX** (`App.js`)
  - `fetch` + `ReadableStream` SSE consumer
  - Blinking cursor (animate-pulse) while streaming
  - Auto-scroll to bottom via `useRef` + `useEffect`
  - Send button disabled during stream; input cleared immediately on submit
  - Citations rendered in a dedicated "Sources" section below each answer
  - Dynamic tab grid: `grid-cols-3` for students, `grid-cols-4` for professors
  - Long citation filenames truncated with `truncate` CSS
- [x] **17 streaming tests** added in `/app/backend/tests/test_streaming.py` (100% pass)
**Date: April 2026**
- [x] **Provider abstraction** — `BaseGenerator` ABC in `rag/base_generator.py`
- [x] **OpenAIGenerator** — Real GPT calls via `emergentintegrations` (`rag/generator.py`)
  - Model configurable via `OPENAI_MODEL` (default code: `gpt-5.4-mini`; Emergent key uses `gpt-5.2`)
  - Timeout handling (`asyncio.wait_for`, `OPENAI_TIMEOUT_SECONDS`)
  - Auth/rate-limit error handling with graceful `FALLBACK_ANSWER`
  - Structured logging: latency_ms, tokens_est, session_id
  - Token count stored in `QueryLog.token_count`
- [x] **MockLLMGenerator** kept for offline/test use (`LLM_PROVIDER=mock`)
- [x] **create_generator() factory** resolves provider from env vars
- [x] **Embedding abstraction** — `create_embedding_model()` factory
  - `EmbeddingModel` (SentenceTransformer, local, default)
  - `OpenAIEmbeddingModel` (text-embedding-3-small/large, optional)
- [x] **VectorStore** `embedding_dim` now configurable
- [x] **23 pytest tests** passing in `backend/tests/`
- [x] **`.env.example`** with full documentation of all env vars
- [x] `emergentintegrations`, `pytest-asyncio` added to requirements.txt

---

## What's NOT Implemented (Backlog)

### P0 - Critical (all resolved)
- [x] JWT enforcement on protected routes (`/api/ask`, `/api/ingest/*`, `/api/admin/*`) ✅ Sprint 2
- [x] Persist JWT token in `localStorage` — session survives page refresh ✅ Sprint 2
- [x] Real OpenAI GPT generation ✅ Sprint 1
- [x] SSE streaming chat ✅ Sprint 1

### P1 - Important
- [ ] Conversation persistence
- [ ] Rate limiting
- [ ] Monitoring dashboards
- [ ] Document versioning
- [ ] CI/CD pipeline

### P2 - Nice to Have
- [ ] Evaluation harness
- [ ] PDF viewer with highlights
- [ ] Batch document upload
- [ ] Cloud deployment guide

---

## File References

### Documentation
- `/docs/REPO_AUDIT.md` - Current state analysis
- `/docs/TARGET_ARCHITECTURE.md` - Future architecture
- `/docs/DATABASE_SCHEMA.md` - PostgreSQL schema
- `/docs/SPRINT_PLAN.md` - Implementation plan
- `/docs/adr/*.md` - Architecture decisions

### Backend Core
- `/app/backend/server.py` - FastAPI application
- `/app/backend/models.py` - Pydantic models
- `/app/backend/auth.py` - Authentication (needs upgrade)

### RAG Components
- `/app/backend/rag/generator.py` - **MOCK** (needs Ollama)
- `/app/backend/rag/retriever.py` - Hybrid retrieval
- `/app/backend/rag/vector_store.py` - ChromaDB (→ Qdrant)
- `/app/backend/rag/embeddings.py` - Sentence Transformers
- `/app/backend/rag/chunker.py` - Text chunking

### Ingestion
- `/app/backend/ingestion/pdf_parser.py`
- `/app/backend/ingestion/docx_parser.py`
- `/app/backend/ingestion/pptx_parser.py`
- `/app/backend/ingestion/txt_parser.py`
- `/app/backend/ingestion/web_parser.py`

### Frontend
- `/app/frontend/src/App.js` - Monolithic React app

### Infrastructure
- `/app/docker-compose.yml` - Local services

---

## Next Actions

### Immediate (Sprint 1)
1. Set up GitHub Actions CI workflow
2. Add PostgreSQL to docker-compose
3. Create Alembic migration infrastructure
4. Add pytest test framework
5. Add linting to CI

### Following (Sprint 2)
1. Implement JWT v2 with refresh tokens
2. Create User model in PostgreSQL
3. Create Workspace/WorkspaceMember models
4. Update auth endpoints

---

## Known Issues

1. **LLM is mocked** - generator.py doesn't call any real LLM
2. **No auth enforcement** - Endpoints accept user_email without JWT validation
3. **Single tenant** - All users share same vector space
4. **Synchronous ingestion** - Large files block HTTP requests
5. **No conversation history** - Chat resets on page refresh

---

**END OF PRD**
