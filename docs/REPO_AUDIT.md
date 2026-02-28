# Repository Audit - ClassroomRAG

**Date**: December 2025  
**Auditor**: Staff Engineer  
**Scope**: Full-stack RAG application

---

## 1. Current Folder Structure

```
/app/
├── backend/
│   ├── server.py              # Main FastAPI app (454 lines)
│   ├── models.py              # Pydantic models (102 lines)
│   ├── auth.py                # JWT authentication (115 lines)
│   ├── requirements.txt       # Python dependencies (154 packages)
│   ├── .env                   # Environment config
│   ├── data/
│   │   └── chroma/            # ChromaDB persistence
│   ├── ingestion/
│   │   ├── __init__.py
│   │   ├── pdf_parser.py      # PyPDF2-based extraction
│   │   ├── docx_parser.py     # python-docx extraction
│   │   ├── pptx_parser.py     # python-pptx extraction
│   │   ├── txt_parser.py      # Plain text extraction
│   │   └── web_parser.py      # BeautifulSoup web scraper
│   └── rag/
│       ├── __init__.py
│       ├── chunker.py         # Semantic text chunking
│       ├── embeddings.py      # Sentence Transformers
│       ├── generator.py       # MOCK LLM (NOT REAL)
│       ├── retriever.py       # Hybrid retrieval (vector + BM25)
│       └── vector_store.py    # ChromaDB wrapper
├── frontend/
│   ├── src/
│   │   ├── App.js             # MONOLITHIC React component (507 lines)
│   │   ├── App.css            # Styles
│   │   └── components/ui/     # shadcn/ui components
│   ├── package.json
│   └── .env
├── tests/
│   └── test_system.py         # Basic integration tests
├── sample_docs/               # Sample test documents
├── docker-compose.yml         # Qdrant + MongoDB (UNUSED - uses ChromaDB)
├── README.md                  # Documentation
├── QUICKSTART.md
├── API_GUIDE.md
└── DEPLOYMENT.md
```

---

## 2. Current API Endpoints

| Method | Endpoint | Description | Auth Required |
|--------|----------|-------------|---------------|
| POST | `/api/auth/register` | Register new user | No |
| POST | `/api/auth/login` | Login, returns JWT | No |
| GET | `/api/auth/me` | Get current user | Yes (broken) |
| POST | `/api/ingest/upload` | Upload document file | No (user_email in form) |
| POST | `/api/ingest/web` | Ingest URL content | No (user_email in form) |
| POST | `/api/ask` | Ask question, get RAG answer | No (user_email in form) |
| POST | `/api/admin/reset` | Reset knowledge base | No (user_email in form) |
| GET | `/api/admin/stats` | Get usage statistics | No |
| GET | `/api/admin/documents` | List all documents | No |
| DELETE | `/api/admin/documents/{id}` | Delete document | No (user_email in form) |
| GET | `/api/health` | Health check | No |

### Critical Security Issues:
1. **No token validation on protected endpoints** - All endpoints accept `user_email` as form data without validating JWT
2. **No RBAC enforcement** - Professor-only endpoints are not protected
3. **No rate limiting** - All endpoints are unthrottled

---

## 3. Data Flow Diagrams

### 3.1 Document Ingestion Flow (Current)

```
┌──────────────┐     ┌─────────────┐     ┌──────────────┐
│   Frontend   │────▶│   Upload    │────▶│   Parser     │
│   (App.js)   │     │  Endpoint   │     │  (pdf/docx)  │
└──────────────┘     └─────────────┘     └──────┬───────┘
                                                │
                                                ▼
                     ┌─────────────┐     ┌──────────────┐
                     │  ChromaDB   │◀────│   Chunker +  │
                     │ (Vectors)   │     │  Embeddings  │
                     └─────────────┘     └──────────────┘
                                                │
                                                ▼
                     ┌─────────────┐     ┌──────────────┐
                     │  MongoDB    │◀────│  Document    │
                     │ (Metadata)  │     │  Record      │
                     └─────────────┘     └──────────────┘
```

**Issues:**
- Synchronous processing blocks HTTP response
- No progress tracking
- No retry logic on failures
- No versioning - re-uploading creates duplicates

### 3.2 Query/RAG Flow (Current)

```
┌──────────────┐     ┌─────────────┐     ┌──────────────┐
│   Question   │────▶│  /api/ask   │────▶│  Embeddings  │
│   (User)     │     │  Endpoint   │     │  (Encode)    │
└──────────────┘     └─────────────┘     └──────┬───────┘
                                                │
                                                ▼
                     ┌─────────────┐     ┌──────────────┐
                     │  ChromaDB   │────▶│  Retriever   │
                     │  (Search)   │     │  (Hybrid)    │
                     └─────────────┘     └──────┬───────┘
                                                │
                                                ▼
                     ┌─────────────┐     ┌──────────────┐
                     │  MOCK LLM   │────▶│  Response    │
                     │ (NO REAL!)  │     │  + Citations │
                     └─────────────┘     └──────────────┘
```

**Issues:**
- **LLM is MOCKED** - Just concatenates retrieved text
- No confidence scoring
- No fallback for low-confidence results
- No conversation history

---

## 4. Current Database Schema

### 4.1 MongoDB Collections

**`users` collection:**
```json
{
  "id": "uuid-string",
  "email": "user@example.com",
  "full_name": "John Doe",
  "role": "professor|student",
  "hashed_password": "bcrypt-hash",
  "created_at": "ISO-datetime"
}
```

**`documents` collection:**
```json
{
  "id": "uuid-string",
  "filename": "lecture.pdf",
  "source_type": "pdf|docx|pptx|txt|web",
  "total_chunks": 15,
  "uploaded_by": "user@example.com",
  "uploaded_at": "ISO-datetime",
  "status": "processing|completed|failed"
}
```

**`query_logs` collection:**
```json
{
  "id": "uuid-string",
  "question": "What is binary search?",
  "answer": "...",
  "user_id": "user@example.com",
  "user_role": "student",
  "sources_used": 3,
  "latency_ms": 450.5,
  "found_answer": true,
  "timestamp": "ISO-datetime"
}
```

### 4.2 ChromaDB Schema

**`classroom_rag` collection:**
```python
{
  "id": "uuid-string",
  "embedding": [float, ...],  # 384-dim (MiniLM)
  "document": "chunk text...",
  "metadata": {
    "source_type": "pdf",
    "filename": "lecture.pdf",
    "uploaded_by": "user@email",
    "chunk_index": 0,
    "page_number": 1,  # optional
    "section": "...",   # optional
    "heading": "..."    # optional
  }
}
```

**Issues:**
- No `workspace_id` or `course_id` - single tenant only
- No document version tracking
- No chunk-to-document mapping for deletion

---

## 5. Technology Stack Analysis

| Component | Current | Status | Issues |
|-----------|---------|--------|--------|
| Backend Framework | FastAPI | ✅ Good | Keep |
| Database | MongoDB (Motor async) | ✅ Good | Keep for metadata |
| Vector Store | ChromaDB (embedded) | ⚠️ Limited | Consider Qdrant for multi-tenant |
| Embeddings | all-MiniLM-L6-v2 | ✅ Good | Keep |
| LLM | **MOCKED** | ❌ Broken | Must integrate Ollama |
| Auth | JWT + bcrypt | ⚠️ Basic | Need refresh tokens |
| Frontend | React (monolithic) | ⚠️ Tech Debt | Needs componentization |
| Testing | Basic pytest | ⚠️ Limited | Need comprehensive suite |
| Background Jobs | None | ❌ Missing | Need Celery/RQ |
| Rate Limiting | None | ❌ Missing | Need Redis |
| Monitoring | None | ❌ Missing | Need Prometheus |
| Logging | Basic | ⚠️ Limited | Need structured logging |

---

## 6. Critical Gaps for Production

### 6.1 Showstoppers (P0)
1. **LLM is mocked** - Core functionality broken
2. **No real authentication enforcement** - Anyone can impersonate users
3. **No multi-tenancy** - Cannot isolate workspaces/courses

### 6.2 Reliability Issues (P1)
1. **Synchronous ingestion** - Large files block server
2. **No job queue** - No retry, no progress, no recovery
3. **No rate limiting** - Vulnerable to abuse/DDoS
4. **No health monitoring** - Blind to failures

### 6.3 Data Integrity Issues (P1)
1. **No document versioning** - Re-uploads create duplicates
2. **No conversation persistence** - Chat history lost on refresh
3. **Chunk deletion incomplete** - MongoDB deleted but vectors remain

### 6.4 Scalability Issues (P2)
1. **Single ChromaDB collection** - All users share vectors
2. **No caching** - Repeated queries hit DB every time
3. **Monolithic frontend** - Hard to maintain

---

## 7. Recommended Migration Path

### Phase 1: Foundation (Sprints 1-2)
- Add PostgreSQL for relational data
- Implement proper JWT with refresh tokens
- Add Redis for rate limiting
- Set up basic CI/CD

### Phase 2: Multi-Tenancy (Sprints 3-4)
- Design workspace/course data model
- Implement tenant isolation in vector store
- Add RBAC middleware

### Phase 3: Production Pipeline (Sprints 5-6)
- Add Celery/RQ for background jobs
- Implement document versioning
- Add incremental re-indexing

### Phase 4: Quality & Observability (Sprints 7-8)
- Integrate real LLM (Ollama)
- Add Prometheus + Grafana
- Implement confidence scoring
- Add conversation persistence

### Phase 5: Hardening (Sprints 9-10)
- Evaluation harness
- Regression testing in CI
- Security audit
- Cloud deployment docs

---

## 8. Files Requiring Major Changes

| File | Change Type | Priority |
|------|-------------|----------|
| `backend/rag/generator.py` | Complete rewrite (Ollama) | P0 |
| `backend/server.py` | Add auth middleware, refactor | P0 |
| `backend/auth.py` | Add refresh tokens | P0 |
| `backend/rag/vector_store.py` | Add tenant isolation | P1 |
| `backend/models.py` | Add workspace/course models | P1 |
| `frontend/src/App.js` | Split into components | P2 |
| `docker-compose.yml` | Add all services | P1 |
| `tests/` | Add comprehensive suite | P1 |

---

**END OF AUDIT**
