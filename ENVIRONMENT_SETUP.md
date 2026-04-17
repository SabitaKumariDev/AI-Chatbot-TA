# Production Environment Setup Guide

Complete reference for all environment variables used in ClassroomRAG.

---

## Backend Environment Variables (`/app/backend/.env`)

### Database & Cache

```env
# MongoDB Configuration
MONGO_URL="mongodb://localhost:27017"
# Production with auth: mongodb://username:password@host:port/db_name?authSource=admin
DB_NAME="classroom_rag_db"

# Redis Configuration (Rate Limiting + Celery Broker)
REDIS_URL="redis://localhost:6379/0"
# Production with password: redis://:password@host:port/0
```

**Required:** ✅ MONGO_URL, DB_NAME, REDIS_URL

---

### Celery (Async Task Processing)

```env
# Celery Broker (Task Queue)
CELERY_BROKER_URL="redis://localhost:6379/0"

# Celery Result Backend (Task Results Storage)
CELERY_RESULT_BACKEND="redis://localhost:6379/1"
```

**Required:** ✅ CELERY_BROKER_URL, CELERY_RESULT_BACKEND  
**Note:** Must match REDIS_URL authentication if password-protected.

---

### Vector Store

```env
# ChromaDB Persistence Directory
CHROMA_PERSIST_DIR="./data/chroma"
```

**Required:** ✅ CHROMA_PERSIST_DIR  
**Production:** Use absolute path or persistent volume mount:
- Docker: `/data/chroma`
- Bare metal: `/var/lib/classroomrag/chroma`

---

### RAG Engine Configuration

```env
# Text Chunking
CHUNK_SIZE="800"              # Characters per chunk (600-1000 recommended)
CHUNK_OVERLAP="100"           # Overlap between chunks (10-20% of CHUNK_SIZE)

# Retrieval
K_RESULTS="8"                 # Number of chunks to retrieve (5-10 recommended)
MIN_RETRIEVAL_SCORE="0.10"    # Minimum similarity score (0.0-1.0)

# Embedding Model (Local)
EMBEDDING_PROVIDER="local"    # Options: "local" | "openai"
EMBEDDING_MODEL="all-MiniLM-L6-v2"  # Sentence-transformers model name
# Alternatives: "paraphrase-MiniLM-L3-v2" (faster), "all-mpnet-base-v2" (better quality)
```

**Required:** ✅ CHUNK_SIZE, CHUNK_OVERLAP, K_RESULTS, EMBED_MODEL

---

### Hybrid Retrieval Tuning

```env
# Retrieval Quality Enhancements
ENABLE_RERANKING="false"           # Cross-encoder reranking (adds 200-500ms latency)
ENABLE_QUERY_EXPANSION="true"      # Semantic query expansion (improves recall)
RERANK_MODEL="cross-encoder/ms-marco-MiniLM-L-6-v2"  # Reranker model
QUERY_EXPANSION_COUNT="2"          # Number of expanded queries to generate

# Hybrid Search Weights (must sum to 1.0)
VECTOR_WEIGHT="0.6"                # Dense vector search weight
BM25_WEIGHT="0.4"                  # Sparse BM25 keyword search weight
```

**Required:** ✅ ENABLE_RERANKING, ENABLE_QUERY_EXPANSION, VECTOR_WEIGHT, BM25_WEIGHT  
**Production Recommendation:** 
- Low-latency use case: `ENABLE_RERANKING=false`
- High-quality use case: `ENABLE_RERANKING=true` (expect ~300ms added latency)

---

### LLM Integration

```env
# LLM Provider
LLM_PROVIDER="openai"              # Options: "openai" | "anthropic" | "gemini"

# Emergent Universal Key (supports OpenAI, Anthropic, Gemini)
EMERGENT_LLM_KEY="sk-emergent-xxxxxxxxxxxxxx"

# OpenAI Specific
OPENAI_MODEL="gpt-5.2"             # Model: "gpt-5.2" | "gpt-4o" | "gpt-4o-mini"
OPENAI_TIMEOUT_SECONDS="60"        # Request timeout
OPENAI_REASONING_EFFORT=""         # Optional: "low" | "medium" | "high" (for o1 models)
```

**Required:** ✅ LLM_PROVIDER, EMERGENT_LLM_KEY (or direct API key), OPENAI_MODEL (if using OpenAI)  
**Security:** Never commit API keys to version control. Use secrets management.

---

### Authentication & Authorization

```env
# JWT Configuration
JWT_SECRET_KEY="your-secret-key-change-in-production"
# Generate with: openssl rand -hex 32

# Professor Registration
PROFESSOR_CODE="classroom-rag-prof-2026"  # Secret code to register as professor
PROFESSOR_EMAIL="professor@classroom.edu" # Default professor account (for seeding)
PROFESSOR_PASSWORD="ProfPass123!"         # Default professor password (for seeding)
PROFESSOR_NAME="Dr. Jane Smith"           # Default professor name
```

**Required:** ✅ JWT_SECRET_KEY, PROFESSOR_CODE  
**Production:** Change default PROFESSOR_CODE to custom secret value.  
**Security:** Ensure JWT_SECRET_KEY is at least 32 characters, cryptographically random.

---

### Rate Limiting

```env
# Global Rate Limiting
RATE_LIMIT_ENABLED="true"          # Enable/disable rate limiting (set "false" in CI/dev)

# Auth Endpoints (per IP address)
RATE_LIMIT_AUTH_REQUESTS="10"      # Max requests
RATE_LIMIT_AUTH_WINDOW="60"        # Time window (seconds)

# Ask/RAG Endpoints (per authenticated user)
RATE_LIMIT_ASK_REQUESTS="20"
RATE_LIMIT_ASK_WINDOW="60"

# Ingestion Endpoints (per authenticated user)
RATE_LIMIT_INGEST_REQUESTS="10"
RATE_LIMIT_INGEST_WINDOW="3600"    # 1 hour

# Job Status Polling (per authenticated user)
RATE_LIMIT_JOBS_REQUESTS="120"
RATE_LIMIT_JOBS_WINDOW="60"
```

**Required:** ✅ RATE_LIMIT_ENABLED  
**Optional:** All individual limit settings (fallback to defaults if missing)  
**Production Tuning:** Adjust based on user base and infrastructure capacity.

| Endpoint Class | Default Limit | Scope       | Purpose |
|----------------|---------------|-------------|---------|
| `auth`         | 10/60s        | per IP      | Brute-force protection |
| `ask`          | 20/60s        | per user    | LLM cost control |
| `ingest`       | 10/hour       | per user    | Processing quota |
| `jobs`         | 120/60s       | per user    | Polling-friendly |

---

### CORS Configuration

```env
# Cross-Origin Resource Sharing
CORS_ORIGINS="*"
# Production: Comma-separated domains (no trailing slash)
# CORS_ORIGINS="https://classroomrag.com,https://app.classroomrag.com"
```

**Required:** ✅ CORS_ORIGINS  
**Production:** Set to specific domains for security. Avoid `*` wildcard.

---

### Logging & Observability

```env
# Log Level
LOG_LEVEL="INFO"  # Options: "DEBUG" | "INFO" | "WARNING" | "ERROR" | "CRITICAL"
```

**Required:** ✅ LOG_LEVEL  
**Development:** Use `DEBUG` for verbose output.  
**Production:** Use `INFO` or `WARNING` to reduce log volume.

---

### Web Scraping (Optional)

```env
# Domain Whitelist for URL Ingestion
ALLOW_CRAWL_DOMAINS=""
# Example: "example.com,docs.python.org,wikipedia.org"
# Empty = allow all domains (respects robots.txt)
```

**Optional:** Leave empty to allow all domains.  
**Security:** Set allowlist if you want to restrict URL ingestion sources.

---

## Frontend Environment Variables (`/app/frontend/.env`)

```env
# Backend API URL
REACT_APP_BACKEND_URL=http://localhost:8001
# Production: https://api.classroomrag.com (no /api suffix)

# WebSocket Port (for HMR in development)
WDS_SOCKET_PORT=443

# Visual Editing (Emergent Platform)
REACT_APP_ENABLE_VISUAL_EDITS=false

# Health Check (Emergent Platform)
ENABLE_HEALTH_CHECK=false
```

**Required:** ✅ REACT_APP_BACKEND_URL  
**Production:** Must match your backend deployment URL.

---

## Environment Variable Security Best Practices

### 1. Never Commit Secrets to Git

```bash
# Verify .env files are in .gitignore
cat .gitignore | grep .env

# Check for accidentally committed secrets
git log -p | grep -i "emergent_llm_key\|jwt_secret"
```

### 2. Use Environment Variable Management

**Docker/Kubernetes:**
```yaml
# docker-compose.yml
services:
  backend:
    env_file:
      - .env.prod  # Not committed to git
    environment:
      - JWT_SECRET_KEY=${JWT_SECRET_KEY}  # Passed from CI/CD
```

**Cloud Platforms:**
- AWS: Use AWS Secrets Manager or Parameter Store
- GCP: Use Google Secret Manager
- Azure: Use Azure Key Vault
- Heroku: Use Heroku Config Vars

### 3. Rotate Secrets Regularly

```bash
# Generate new JWT secret every 90 days
openssl rand -hex 32

# Generate new professor code
openssl rand -hex 16

# Update .env and restart services
sudo supervisorctl restart backend
```

### 4. Principle of Least Privilege

- Dev environment: Use separate API keys with lower rate limits
- Staging environment: Use separate database with sample data
- Production environment: Full secrets with maximum security

---

## Validation Script

```bash
#!/bin/bash
# validate_env.sh - Check if all required environment variables are set

cd /app/backend

echo "Validating backend environment variables..."

REQUIRED_VARS=(
  "MONGO_URL"
  "DB_NAME"
  "REDIS_URL"
  "CELERY_BROKER_URL"
  "CELERY_RESULT_BACKEND"
  "CHROMA_PERSIST_DIR"
  "JWT_SECRET_KEY"
  "PROFESSOR_CODE"
  "EMERGENT_LLM_KEY"
  "OPENAI_MODEL"
  "RATE_LIMIT_ENABLED"
  "CORS_ORIGINS"
)

MISSING_VARS=()

for var in "${REQUIRED_VARS[@]}"; do
  if ! grep -q "^${var}=" .env 2>/dev/null; then
    MISSING_VARS+=("$var")
  fi
done

if [ ${#MISSING_VARS[@]} -eq 0 ]; then
  echo "✅ All required environment variables are set."
else
  echo "❌ Missing required environment variables:"
  printf '  - %s\n' "${MISSING_VARS[@]}"
  exit 1
fi

# Validate JWT secret strength
JWT_SECRET=$(grep "^JWT_SECRET_KEY=" .env | cut -d '=' -f2 | tr -d '"')
if [ ${#JWT_SECRET} -lt 32 ]; then
  echo "⚠️  Warning: JWT_SECRET_KEY should be at least 32 characters"
fi

# Check for default values in production
if [ "$ENVIRONMENT" = "production" ]; then
  if grep -q "your-secret-key-change-in-production" .env; then
    echo "❌ ERROR: Default JWT_SECRET_KEY detected in production!"
    exit 1
  fi
  if grep -q "classroom-rag-prof-2026" .env; then
    echo "⚠️  Warning: Default PROFESSOR_CODE detected in production"
  fi
  if grep -q 'CORS_ORIGINS="\*"' .env; then
    echo "⚠️  Warning: CORS set to wildcard (*) in production"
  fi
fi

echo "✅ Environment validation complete."
```

**Usage:**
```bash
chmod +x validate_env.sh
./validate_env.sh
```

---

## Quick Reference Table

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `MONGO_URL` | ✅ | `mongodb://localhost:27017` | MongoDB connection string |
| `REDIS_URL` | ✅ | `redis://localhost:6379/0` | Redis connection string |
| `JWT_SECRET_KEY` | ✅ | (must generate) | JWT signing secret |
| `EMERGENT_LLM_KEY` | ✅ | (must provide) | API key for LLM |
| `PROFESSOR_CODE` | ✅ | `classroom-rag-prof-2026` | Professor registration code |
| `CHUNK_SIZE` | ✅ | `800` | Text chunk size |
| `K_RESULTS` | ✅ | `8` | Retrieval top-K |
| `ENABLE_RERANKING` | ✅ | `false` | Cross-encoder reranking |
| `RATE_LIMIT_ENABLED` | ✅ | `true` | Enable rate limiting |
| `CORS_ORIGINS` | ✅ | `*` | Allowed CORS origins |
| `LOG_LEVEL` | ✅ | `INFO` | Logging verbosity |
| `ALLOW_CRAWL_DOMAINS` | ❌ | `""` | URL ingestion whitelist |

---

## Support

For issues with environment configuration:
- **Documentation**: [DEPLOYMENT.md](DEPLOYMENT.md)
- **Production Guide**: [DEPLOYMENT_PRODUCTION.md](DEPLOYMENT_PRODUCTION.md)
- **QA Checklist**: [QA_CHECKLIST.md](QA_CHECKLIST.md)
