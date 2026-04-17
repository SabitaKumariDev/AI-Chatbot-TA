# ClassroomRAG - Production-Grade Multi-Tenant SaaS RAG Platform

A production-ready, multi-tenant Retrieval-Augmented Generation (RAG) system for educational institutions. Upload course materials (PDF, DOCX, PPTX, TXT, websites) and get AI-powered answers with citations, featuring role-based access control, student enrollment management, and advanced hybrid retrieval.

## 🌟 Key Features

### Core Functionality
- **Multi-Format Support**: PDF, DOCX, PPTX, TXT files and web URLs with async background processing
- **Accurate Citations**: Every answer includes exact source references (page numbers, sections, URLs)
- **Role-Based Access Control**: Professor (admin) and Student roles with course enrollment system
- **Advanced Hybrid Retrieval**: Combines vector similarity (dense embeddings), BM25 keyword search, and optional cross-encoder reranking
- **Streaming Responses**: Real-time answer streaming with Server-Sent Events (SSE)
- **Conversation Management**: Multi-turn conversations with full history tracking

### Production Features
- **Async Document Processing**: Celery + Redis for background ingestion with progress tracking
- **Multi-Tenancy**: Complete workspace and course isolation with ChromaDB per-course collections
- **Rate Limiting**: Redis-backed sliding window rate limiting (configurable per-endpoint)
- **Structured Logging**: JSON-formatted logs with distributed tracing (X-Request-ID)
- **Prometheus Metrics**: RAG latency, retrieval quality, job stats, rate limit hits
- **Automated CI/CD**: GitHub Actions with regression testing and quality gates
- **Student Enrollment System**: Database-level access control with professor-managed enrollments
- **Health Checks**: Liveness, readiness, and dependency health endpoints

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────┐
│                   React Frontend                        │
│   (Modern UI + Real-time Chat + Course Management)     │
└──────────────────────┬──────────────────────────────────┘
                       │
                       │ HTTP/REST + SSE Streaming
                       ▼
┌─────────────────────────────────────────────────────────┐
│                  FastAPI Backend                        │
│  ┌──────────┬───────────────┬──────────────────────┐   │
│  │   Auth   │   RAG Engine  │   Observability      │   │
│  │  (JWT +  │  (Hybrid      │   (Prometheus +      │   │
│  │   RBAC)  │   Retrieval)  │    Structured Logs)  │   │
│  └──────────┴───────────────┴──────────────────────┘   │
└───┬─────────────────┬───────────────┬──────────────────┘
    │                 │               │
    ▼                 ▼               ▼
┌─────────┐   ┌──────────────┐   ┌─────────┐
│  Redis  │   │   MongoDB    │   │ChromaDB │
│(Celery +│   │  (Metadata + │   │ (Vector │
│ Rate    │   │   Tenancy)   │   │  Store) │
│ Limit)  │   └──────────────┘   └─────────┘
└────┬────┘
     │
     ▼
┌─────────────┐
│Celery Worker│
│ (Async      │
│  Ingestion) │
└─────────────┘
```

## 🚀 Quick Start

### Prerequisites
- Python 3.9+
- Node.js 16+ & Yarn
- MongoDB 5.0+
- Redis 6.0+
- 4GB+ RAM recommended

### Installation

1. **Clone the repository**
   ```bash
   git clone <repository-url>
   cd classroomrag
   ```

2. **Backend Setup**
   ```bash
   cd backend
   pip install -r requirements.txt
   ```

3. **Frontend Setup**
   ```bash
   cd frontend
   yarn install
   ```

4. **Environment Configuration**
   ```bash
   # backend/.env - Key settings:
   MONGO_URL="mongodb://localhost:27017"
   REDIS_URL="redis://localhost:6379/0"
   EMERGENT_LLM_KEY="your-emergent-api-key"
   OPENAI_MODEL="gpt-5.2"
   PROFESSOR_CODE="classroom-rag-prof-2026"
   JWT_SECRET_KEY="<generate-secure-key>"
   
   # frontend/.env
   REACT_APP_BACKEND_URL=http://localhost:8001
   ```

5. **Start Services**
   ```bash
   # Terminal 1: Redis (if not running)
   redis-server
   
   # Terminal 2: MongoDB (if not running)
   mongod
   
   # Terminal 3: Celery Worker
   cd backend
   celery -A celery_app worker --loglevel=info
   
   # Terminal 4: FastAPI Backend
   cd backend
   python seed.py  # Create default professor account
   uvicorn server:app --host 0.0.0.0 --port 8001 --reload
   
   # Terminal 5: React Frontend
   cd frontend
   yarn start
   ```

6. **Access Application**
   - React UI: http://localhost:3000
   - API Docs: http://localhost:8001/docs
   - Health: http://localhost:8001/api/health
   - Metrics: http://localhost:8001/api/metrics

## 📖 Usage Guide

### 1. Authentication & Roles

**Professor Registration** (with code):
- Email: professor@classroom.edu
- Password: ProfPass123!
- Professor Code: classroom-rag-prof-2026

**Student Registration**:
- No professor code needed
- Students see only enrolled courses

### 2. Course & Enrollment Management (Professors)

1. **Create Courses**: Set course name, code (e.g., "CS101"), description
2. **Manage Enrollments**: 
   - View all students in system
   - Enroll students in specific courses
   - Remove students from courses
3. **Upload Materials**: 
   - Files processed asynchronously in background
   - Track job progress in real-time
   - Automatic chunking, embedding, and indexing

### 3. Document Ingestion

**Supported Formats:**
- PDF, DOCX, PPTX, TXT documents
- Website URLs (respects robots.txt)

**Async Processing Pipeline:**
1. Upload triggers Celery background job
2. Track progress: queued → parsing → chunking → embedding → indexing → completed
3. Real-time status updates via polling
4. Automatic error retry logic

### 4. Ask Questions

- Select a course (students: enrolled only)
- Type question in chat
- Receive streaming answer with citations
- Multi-turn conversations saved automatically

**Example:**
```
Q: Explain binary search trees

A: According to the course materials (DataStructures.pdf, p.14), 
a binary search tree (BST) is a binary tree where each node 
follows the ordering property: left subtree < node < right subtree...

📚 Citations:
1. PDF: DataStructures.pdf, p.14, "Binary Search Trees"
2. DOCX: Algorithms_Lecture.docx, "Search Trees"
```

### 5. Advanced Features

- **Streaming Mode**: Real-time token-by-token responses
- **Conversation History**: Resume previous conversations
- **Cross-Encoder Reranking**: Optional (set `ENABLE_RERANKING=true`)
- **Query Expansion**: Automatic semantic query enhancement

## 🔧 Configuration

### Environment Variables (`backend/.env`)

```env
# Database & Cache
MONGO_URL="mongodb://localhost:27017"
DB_NAME="classroom_rag_db"
REDIS_URL="redis://localhost:6379/0"

# Vector Store
CHROMA_PERSIST_DIR="./data/chroma"

# RAG Engine
CHUNK_SIZE="800"              # Characters per chunk
CHUNK_OVERLAP="100"           # Overlap between chunks
K_RESULTS="8"                 # Top K results to retrieve
EMBED_MODEL="all-MiniLM-L6-v2"

# Retrieval Quality
ENABLE_RERANKING="false"      # Cross-encoder reranking (adds latency)
ENABLE_QUERY_EXPANSION="true" # Semantic query expansion
VECTOR_WEIGHT="0.6"           # Hybrid retrieval: vector weight
BM25_WEIGHT="0.4"             # Hybrid retrieval: BM25 weight

# LLM Integration
LLM_PROVIDER="openai"
EMERGENT_LLM_KEY="your-key"   # Universal key for OpenAI/Anthropic/Gemini
OPENAI_MODEL="gpt-5.2"

# Rate Limiting
RATE_LIMIT_ENABLED="true"
RATE_LIMIT_AUTH_REQUESTS="10"      # Per IP
RATE_LIMIT_AUTH_WINDOW="60"        # Seconds
RATE_LIMIT_ASK_REQUESTS="20"       # Per user
RATE_LIMIT_ASK_WINDOW="60"
RATE_LIMIT_INGEST_REQUESTS="10"
RATE_LIMIT_INGEST_WINDOW="3600"

# Security
JWT_SECRET_KEY="<generate-with-openssl-rand-hex-32>"
PROFESSOR_CODE="classroom-rag-prof-2026"
CORS_ORIGINS="*"  # Set to specific domain in production

# Observability
LOG_LEVEL="INFO"
```

## 🧪 Testing

### Manual API Testing

```bash
# Health check
curl http://localhost:8001/api/health/ready

# Register professor
curl -X POST http://localhost:8001/api/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "email":"prof@test.edu",
    "password":"test123",
    "full_name":"Test Professor",
    "professor_code":"classroom-rag-prof-2026"
  }'

# Login and get token
TOKEN=$(curl -X POST http://localhost:8001/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"prof@test.edu","password":"test123"}' | jq -r '.access_token')

# Upload document (async)
curl -X POST http://localhost:8001/api/ingest/upload \
  -H "Authorization: Bearer $TOKEN" \
  -F "file=@sample.pdf" \
  -F "course_id=<course-id>"

# Track job status
curl http://localhost:8001/api/jobs/<job-id> \
  -H "Authorization: Bearer $TOKEN"

# Ask question
curl -X POST http://localhost:8001/api/ask \
  -H "Authorization: Bearer $TOKEN" \
  -F "question=What is binary search?" \
  -F "course_id=<course-id>"
```

### Automated Testing

```bash
# Run backend tests
cd backend
pytest tests/ -v

# Run CI regression tests
pytest tests/test_sprint3.py -v

# Check code quality
ruff check .
```

## 📊 Monitoring & Observability

### Prometheus Metrics
Access at `http://localhost:8001/api/metrics`

**Key Metrics:**
- `classrag_rag_queries_total`: Total RAG queries by type
- `classrag_rag_retrieval_duration_seconds`: Retrieval latency histogram
- `classrag_rag_generation_duration_seconds`: LLM generation latency
- `classrag_rate_limit_hits_total`: Rate limit violations
- `classrag_ingestion_jobs_total`: Background job counts by status

### Structured Logs
```json
{
  "timestamp": "2025-12-26T10:30:45.123Z",
  "level": "info",
  "event": "rag_query",
  "request_id": "abc-123",
  "user_id": "student@test.edu",
  "course_id": "cs101",
  "retrieval_latency_ms": 145.23,
  "generation_latency_ms": 892.45,
  "chunks_retrieved": 8
}
```

## 🔒 Security Best Practices

1. **Change Default Credentials**
   ```bash
   # Generate strong JWT secret
   openssl rand -hex 32
   
   # Update backend/.env
   JWT_SECRET_KEY="<generated-secret>"
   PROFESSOR_CODE="<your-custom-code>"
   ```

2. **Configure CORS**
   ```env
   CORS_ORIGINS="https://yourdomain.com,https://www.yourdomain.com"
   ```

3. **Enable MongoDB Authentication**
   ```bash
   # Create MongoDB user
   mongo
   > use classroom_rag_db
   > db.createUser({
       user: "classrag_user",
       pwd: "<strong-password>",
       roles: ["readWrite"]
     })
   
   # Update MONGO_URL
   MONGO_URL="mongodb://classrag_user:<password>@localhost:27017/classroom_rag_db"
   ```

4. **Rate Limiting**: Already configured per-endpoint (see `.env`)

## 🚢 Deployment

See comprehensive deployment guides:
- **Production Docker Setup**: [DEPLOYMENT_PRODUCTION.md](DEPLOYMENT_PRODUCTION.md)
- **General Deployment**: [DEPLOYMENT.md](DEPLOYMENT.md)
- **Deployment Checklist**: [DEPLOYMENT_CHECKLIST.md](DEPLOYMENT_CHECKLIST.md)

**Quick Docker Deployment:**
```bash
# Build and start all services
docker-compose -f docker-compose.prod.yml up -d

# View logs
docker-compose -f docker-compose.prod.yml logs -f

# Health check
curl http://localhost:8001/api/health/ready
```

## 🛠️ Development

### Project Structure
```
app/
├── backend/
│   ├── server.py              # Main FastAPI app
│   ├── models.py              # Pydantic models
│   ├── auth.py                # JWT + RBAC
│   ├── rate_limiter.py        # Redis rate limiting
│   ├── celery_app.py          # Celery config
│   ├── database.py            # MongoDB connection
│   ├── seed.py                # Database seeding
│   ├── ingestion/             # Document parsers
│   ├── rag/                   # RAG components
│   │   ├── embeddings.py      # Sentence transformers
│   │   ├── vector_store.py    # ChromaDB multi-tenant
│   │   ├── retriever.py       # Hybrid + reranking
│   │   └── generator.py       # LLM streaming
│   ├── tasks/                 # Celery tasks
│   │   └── ingestion.py       # Async document processing
│   ├── observability/         # Logging + metrics
│   ├── routes/                # API route modules
│   ├── eval/                  # Evaluation harness
│   └── tests/                 # Pytest test suite
├── frontend/
│   ├── src/
│   │   ├── App.js             # Main React component
│   │   └── components/ui/     # shadcn/ui components
│   └── package.json
├── .github/workflows/         # CI/CD pipelines
├── docker-compose.prod.yml    # Production Docker config
└── docs/                      # Additional documentation
```

### Key Technologies
- **Backend**: FastAPI, Motor (async MongoDB), Celery, Redis
- **Frontend**: React 18, shadcn/ui, Tailwind CSS
- **RAG**: sentence-transformers, ChromaDB, rank-bm25, cross-encoder
- **LLM**: OpenAI GPT-5.2 via emergentintegrations
- **Observability**: Prometheus, structured JSON logs
- **Testing**: pytest, GitHub Actions CI

## 📝 License

MIT License - Free for educational and commercial use

## 🤝 Contributing

Contributions welcome! Please:
1. Fork the repository
2. Create a feature branch
3. Add tests for new features
4. Ensure CI passes
5. Submit a pull request

## 📧 Support

For issues and questions:
- **GitHub Issues**: [repository-url]/issues
- **Documentation**: See `/app/docs/` folder
- **API Reference**: http://localhost:8001/docs (when running locally)

---

**Built with ❤️ for next-generation educational AI systems**
