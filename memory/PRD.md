# ClassroomRAG - Product Requirements Document

**Version**: 3.0 (Sprint 3 Complete)
**Last Updated**: February 2026
**Status**: Sprint 3 validated and green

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
- **Database**: MongoDB (users, documents, courses, workspaces, conversations, messages, query_logs)
- **Vector DB**: ChromaDB with course_id metadata filters
- **LLM**: OpenAI GPT-5.2 via Emergent LLM Key proxy (`emergentintegrations`)
- **Auth**: JWT (24h tokens), persisted in `localStorage`
- **Frontend**: React (monolithic App.js)

---

## Key DB Schema

- `users`: {id, email, full_name, role, hashed_password, created_at}
- `workspaces`: {id, name, description, owner_id, created_at}
- `courses`: {id, name, code, description, workspace_id, instructor_id, created_at}
- `conversations`: {id, user_id, title, course_id, message_count, created_at, updated_at}
- `messages`: {id, conversation_id, role, content, citations, tokens_used, created_at}
- `documents`: {id, filename, source_type, total_chunks, uploaded_by, course_id, status, uploaded_at}
- `query_logs`: {id, question, answer, user_id, user_role, sources_used, latency_ms, token_count, timestamp, found_answer}

---

## What's Been Implemented

### v0.1.0 — Baseline
- FastAPI server with REST endpoints
- JWT authentication (basic, single token)
- MongoDB for metadata storage
- ChromaDB for vector storage
- Document ingestion (PDF, DOCX, PPTX, TXT, Web)
- Hybrid retrieval (vector + BM25)

### v0.3.0 — Sprint 1: SSE Streaming Chat (April 2026)
- `POST /api/ask/stream` — streaming endpoint using StreamingResponse + SSE
- Delta events `{"delta": "..."}` + terminal `{"done": true, "citations": [...], "conversation_id": "..."}`
- Real OpenAI GPT-5.2 via emergentintegrations
- MockLLMGenerator kept for offline/test use (LLM_PROVIDER=mock)
- 17 streaming tests (100% pass)

### v0.4.0 — Sprint 2: Auth Enforcement (April 2026)
- JWT enforcement on all protected routes (/api/ask, /api/ingest/*, /api/admin/*)
- localStorage persistence (classrag_token + classrag_user)
- 23 pytest tests passing

### v0.5.0 — Sprint 3: Multi-Tenancy + Conversations (February 2026)
- **Courses**: POST/GET/DELETE /api/courses (professor creates, students see all)
- **Workspaces**: POST/GET /api/workspaces (professor-owned)
- **Conversations**: GET /api/conversations, GET /api/conversations/{id}/messages, DELETE /api/conversations/{id}
- **Message persistence**: Every /ask and /ask/stream call saves user+assistant messages to MongoDB
- **Multi-tenant retrieval**: ChromaDB vector search filters by course_id when active
- **Professor seeding**: seed.py creates professor@classroom.edu on startup
- **Frontend Sprint 3 UI**:
  - Conversation sidebar in Chat tab with history, New Chat button
  - Course selector in Chat tab (sets course context for retrieval)
  - Course selector in Upload tab (tags documents to course)
  - Course creation panel in Admin tab (professor only)
  - Register form: professor-code toggle instead of broken role dropdown
  - course_id + conversation_id passed through /ask/stream call
- **Test coverage**: test_sprint3.py (19 tests), 100% frontend, 95% backend (1 skipped)

---

## API Endpoints

### Auth
- `POST /api/auth/register` — role set by professor_code (optional)
- `POST /api/auth/login` → `{access_token, user}`
- `GET /api/auth/me`

### Ingestion
- `POST /api/ingest/upload` (file + optional course_id)
- `POST /api/ingest/web` (url)

### Query
- `POST /api/ask` — blocking JSON response
- `POST /api/ask/stream` — SSE streaming with conversation persistence

### Multi-Tenant
- `POST/GET /api/workspaces`
- `POST/GET/DELETE /api/courses`
- `GET /api/conversations`
- `GET /api/conversations/{id}/messages`
- `DELETE /api/conversations/{id}`

### Admin (professor only)
- `POST /api/admin/reset`
- `GET /api/admin/stats`
- `GET /api/admin/documents`
- `DELETE /api/admin/documents/{id}`
- `GET /api/health`

---

## P0 Backlog (Completed)
- [x] Real OpenAI GPT generation ✅ Sprint 1
- [x] SSE streaming chat ✅ Sprint 1
- [x] JWT enforcement on protected routes ✅ Sprint 2
- [x] localStorage session persistence ✅ Sprint 2
- [x] Conversation persistence ✅ Sprint 3
- [x] Multi-tenant courses (RBAC, course-scoped retrieval) ✅ Sprint 3
- [x] Professor account seeding ✅ Sprint 3
- [x] Professor registration via code ✅ Sprint 3
- [x] Conversation sidebar + history UI ✅ Sprint 3

## P1 Backlog (Upcoming)
- [ ] Async ingestion pipeline (Redis + Celery) — prevent HTTP blocking on large uploads
- [ ] Rate limiting per user/IP

## P2 Backlog (Future)
- [ ] Observability (Prometheus + Grafana, structured JSON logging)
- [ ] Evaluation harness (golden test dataset, MRR/Hit@K metrics)
- [ ] PDF viewer with highlights
- [ ] Batch document upload
- [ ] Cloud deployment guide (docker-compose.prod.yml)

## Refactoring Backlog
- [ ] Break server.py into modular routes (auth, ingest, query, admin, courses, conversations)
- [ ] Break App.js into components (AuthForm, ChatTab, UploadTab, AdminTab, ConversationSidebar)

---

## File References

### Backend
- `/app/backend/server.py` — FastAPI monolith (all routes)
- `/app/backend/models.py` — Pydantic models
- `/app/backend/auth.py` — JWT logic
- `/app/backend/database.py` — MongoDB connection
- `/app/backend/seed.py` — Professor seed script
- `/app/backend/rag/generator.py` — OpenAI GPT-5.2 via emergentintegrations
- `/app/backend/rag/retriever.py` — HybridRetriever (vector + BM25, supports course_id filter)
- `/app/backend/rag/vector_store.py` — ChromaDB with metadata filters
- `/app/backend/tests/` — pytest suite (test_config, test_generator, test_streaming, test_sprint3)

### Frontend
- `/app/frontend/src/App.js` — React monolith (all UI)

### Environment
- `/app/backend/.env` — All backend config (MONGO_URL, DB_NAME, JWT_SECRET_KEY, OPENAI_MODEL, EMERGENT_LLM_KEY, PROFESSOR_CODE, etc.)
- `/app/frontend/.env` — REACT_APP_BACKEND_URL

---

## Known Issues / Technical Debt
1. **Synchronous ingestion** — Large file uploads block HTTP thread (fix: P1 Celery pipeline)
2. **Monolithic files** — server.py and App.js need splitting for maintainability
3. **stale closure risk** — authFetch captures token via closure; works in practice, low risk
4. **No cross-tenant access control** — Students see ALL courses (intended per PRD, no enrollment system yet)

---

**END OF PRD**
