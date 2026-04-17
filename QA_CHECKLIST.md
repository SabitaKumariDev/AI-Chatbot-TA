# ClassroomRAG - Production QA Checklist

This checklist ensures ClassroomRAG is ready for local development and production deployment.

---

## Pre-Deployment Checklist

### ✅ Configuration

- [ ] **JWT Secret Key**: Generated with `openssl rand -hex 32` and updated in `.env`
- [ ] **Professor Code**: Custom code set (not default `classroom-rag-prof-2026`)
- [ ] **CORS Origins**: Set to specific domains in production (not `*`)
- [ ] **MongoDB URL**: Points to production database with authentication
- [ ] **Redis URL**: Points to production Redis instance with password
- [ ] **Emergent LLM Key**: Valid API key configured
- [ ] **Rate Limits**: Reviewed and adjusted for expected load
- [ ] **Log Level**: Set to `INFO` for production (not `DEBUG`)

### ✅ Security

- [ ] MongoDB authentication enabled with strong passwords
- [ ] Redis password protection enabled
- [ ] HTTPS/TLS configured for production domain
- [ ] Firewall rules configured (ports 22, 80, 443 only)
- [ ] Default test credentials removed or changed
- [ ] Environment variables never committed to version control
- [ ] `.env` files have restricted permissions (600)

### ✅ Database

- [ ] MongoDB indexes created (see DEPLOYMENT.md)
- [ ] Database connection tested
- [ ] Backup strategy implemented
- [ ] Migration scripts run (if applicable)
- [ ] Default professor account seeded (`python seed.py`)

### ✅ Dependencies

- [ ] `backend/requirements.txt` up to date
- [ ] `frontend/package.json` dependencies installed
- [ ] Embedding model downloaded and cached
- [ ] ChromaDB persistence directory created with write permissions

### ✅ Services

- [ ] MongoDB running and accessible
- [ ] Redis running and accessible
- [ ] FastAPI backend starts without errors
- [ ] Celery worker starts and connects to Redis
- [ ] React frontend builds successfully
- [ ] All health checks return 200 OK

---

## Local Development QA

### ✅ Backend API Tests

**Health Checks:**
```bash
# Liveness check
curl -f http://localhost:8001/api/health/live
# Expected: {"status": "alive", "timestamp": "..."}

# Readiness check
curl -f http://localhost:8001/api/health/ready
# Expected: {"status": "ready", "checks": {"mongodb": "healthy", ...}}

# Metrics endpoint
curl http://localhost:8001/api/metrics | grep classrag
# Expected: Prometheus-formatted metrics
```

**Authentication:**
```bash
# Register professor
curl -X POST http://localhost:8001/api/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "email":"qatest-prof@test.edu",
    "full_name":"QA Test Professor",
    "password":"TestPass123!",
    "professor_code":"classroom-rag-prof-2026"
  }'
# Expected: {"access_token": "...", "token_type": "bearer", "user": {...}}

# Login
TOKEN=$(curl -s -X POST http://localhost:8001/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"qatest-prof@test.edu","password":"TestPass123!"}' | jq -r '.access_token')

# Get current user
curl -H "Authorization: Bearer $TOKEN" http://localhost:8001/api/auth/me
# Expected: {"email": "qatest-prof@test.edu", "role": "professor", ...}
```

**Course Management:**
```bash
# Create course
COURSE_ID=$(curl -s -X POST http://localhost:8001/api/courses \
  -H "Authorization: Bearer $TOKEN" \
  -F "name=Test Course" \
  -F "code=TEST101" \
  -F "description=QA Test Course" | jq -r '.id')

# List courses
curl -H "Authorization: Bearer $TOKEN" http://localhost:8001/api/courses
# Expected: {"courses": [{...}]}

# Delete course
curl -X DELETE "http://localhost:8001/api/courses/$COURSE_ID" \
  -H "Authorization: Bearer $TOKEN"
# Expected: {"message": "Course deleted"}
```

**Document Ingestion (Async):**
```bash
# Upload file
JOB_ID=$(curl -s -X POST http://localhost:8001/api/ingest/upload \
  -H "Authorization: Bearer $TOKEN" \
  -F "file=@/app/sample_docs/algorithms.txt" \
  -F "course_id=$COURSE_ID" | jq -r '.job_id')

# Check job status
curl -H "Authorization: Bearer $TOKEN" "http://localhost:8001/api/jobs/$JOB_ID"
# Expected: {"id": "...", "status": "completed", "progress": 100, ...}

# Ingest URL
JOB_ID=$(curl -s -X POST http://localhost:8001/api/ingest/web \
  -H "Authorization: Bearer $TOKEN" \
  -F "url=https://example.com" \
  -F "course_id=$COURSE_ID" | jq -r '.job_id')

# Poll until completed (retry every 2s)
while [ "$(curl -s -H "Authorization: Bearer $TOKEN" "http://localhost:8001/api/jobs/$JOB_ID" | jq -r '.status')" != "completed" ]; do
  sleep 2
done
```

**RAG Query (Non-Streaming):**
```bash
# Ask question
curl -X POST http://localhost:8001/api/ask \
  -H "Authorization: Bearer $TOKEN" \
  -F "question=What is binary search?" \
  -F "course_id=$COURSE_ID"
# Expected: {"answer": "...", "citations": [...], "sources_used": N, ...}
```

**RAG Query (Streaming):**
```bash
# Stream answer
curl -X POST http://localhost:8001/api/ask/stream \
  -H "Authorization: Bearer $TOKEN" \
  -F "question=Explain quicksort" \
  -F "course_id=$COURSE_ID"
# Expected: SSE stream with delta events and final done event
```

**Enrollment Management:**
```bash
# Register student
curl -X POST http://localhost:8001/api/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "email":"qatest-student@test.edu",
    "full_name":"QA Test Student",
    "password":"StudentPass123!"
  }'

# Enroll student (as professor)
curl -X POST "http://localhost:8001/api/courses/$COURSE_ID/enroll" \
  -H "Authorization: Bearer $TOKEN" \
  -F "student_email=qatest-student@test.edu"
# Expected: {"message": "Student ... enrolled successfully", ...}

# List enrolled students
curl -H "Authorization: Bearer $TOKEN" "http://localhost:8001/api/courses/$COURSE_ID/students"
# Expected: {"course": {...}, "students": [...], "total": N}

# Remove student
curl -X DELETE "http://localhost:8001/api/courses/$COURSE_ID/enroll/qatest-student@test.edu" \
  -H "Authorization: Bearer $TOKEN"
# Expected: {"message": "Student ... removed from course"}
```

**Rate Limiting:**
```bash
# Trigger rate limit (auth endpoint: 10 req/60s per IP)
for i in {1..15}; do
  curl -X POST http://localhost:8001/api/auth/login \
    -H "Content-Type: application/json" \
    -d '{"email":"invalid@test.edu","password":"wrong"}' &
done
wait
# Expected: Some requests return 429 Too Many Requests
```

### ✅ Frontend Tests

**Manual Browser Tests:**

1. **Login Flow**
   - [ ] Navigate to http://localhost:3000
   - [ ] Register new professor account
   - [ ] Logout
   - [ ] Login with registered credentials
   - [ ] Session persists on page refresh

2. **Course Management**
   - [ ] Create new course
   - [ ] View course list
   - [ ] Select course from dropdown
   - [ ] Delete course (confirm deletion works)

3. **Document Upload**
   - [ ] Upload PDF file to course
   - [ ] Upload DOCX file to course
   - [ ] Ingest web URL
   - [ ] View ingestion job progress (should update automatically)
   - [ ] Verify job completes successfully

4. **RAG Chat**
   - [ ] Ask question in selected course
   - [ ] Verify answer appears with citations
   - [ ] Click citation links (should expand/highlight)
   - [ ] Test streaming mode (answer appears token-by-token)
   - [ ] Create multiple messages in conversation
   - [ ] Switch conversations from sidebar

5. **Enrollment Management**
   - [ ] Register student account (separate browser/incognito)
   - [ ] As professor: enroll student in course
   - [ ] As student: verify course appears in course list
   - [ ] As student: ask question in enrolled course
   - [ ] As professor: remove student from course
   - [ ] As student: verify course no longer accessible

6. **Admin Features (Professor Only)**
   - [ ] View usage statistics
   - [ ] List all documents
   - [ ] Delete document
   - [ ] Reset knowledge base (with confirmation)

7. **Student Restrictions**
   - [ ] As student: verify cannot upload documents
   - [ ] As student: verify cannot access unenrolled courses
   - [ ] As student: verify cannot see enrollment management UI

### ✅ Error Handling

- [ ] Invalid login credentials show clear error message
- [ ] File upload with unsupported format shows error
- [ ] Asking question without selecting course shows prompt
- [ ] Network error during request shows user-friendly message
- [ ] Rate limit exceeded shows retry-after message
- [ ] 403 Forbidden on unenrolled course shows access denied message

### ✅ Performance

- [ ] Query latency < 2s for typical questions (non-streaming)
- [ ] Streaming starts within 500ms
- [ ] Document upload queues immediately (no blocking)
- [ ] Frontend loads in < 3s on standard connection
- [ ] No memory leaks during extended use (check browser DevTools)

---

## Production Deployment QA

### ✅ Infrastructure

- [ ] All services started via Docker Compose or systemd
- [ ] Services restart automatically on failure
- [ ] Health check endpoints monitored (every 5 min)
- [ ] SSL/TLS certificate valid and auto-renewing
- [ ] CDN configured for static assets (if applicable)
- [ ] Database backups automated daily
- [ ] Log rotation configured

### ✅ Load Testing

```bash
# Install Apache Bench
sudo apt install apache2-utils

# Test health endpoint (baseline)
ab -n 1000 -c 10 http://localhost:8001/api/health/live

# Test authenticated endpoint (need TOKEN)
ab -n 100 -c 5 -H "Authorization: Bearer $TOKEN" \
   "http://localhost:8001/api/courses"

# Expected: All requests succeed, avg latency < 200ms
```

**Recommended Load Testing Tools:**
- [Locust](https://locust.io/): Python-based load testing
- [k6](https://k6.io/): Modern load testing tool
- [Apache JMeter](https://jmeter.apache.org/): Comprehensive load testing

### ✅ Monitoring

- [ ] Prometheus scraping metrics successfully
- [ ] Grafana dashboards configured (if used)
- [ ] Alert rules configured:
  - Backend downtime > 2 min
  - MongoDB connection failures
  - Redis connection failures
  - Celery worker queue backlog > 50 jobs
  - RAG query latency > 5s (p95)
  - Rate limit hit rate > 10%
- [ ] Log aggregation working (ELK, Loki, or CloudWatch)
- [ ] Error tracking service integrated (Sentry, Rollbar, etc.)

### ✅ Backup & Disaster Recovery

```bash
# Test MongoDB backup
mongodump --db classroom_rag_db --out /tmp/test_backup
# Expected: Backup completes without errors

# Test MongoDB restore
mongorestore --drop --db classroom_rag_test /tmp/test_backup/classroom_rag_db
# Expected: Restore completes, test database created

# Test ChromaDB backup
tar -czf /tmp/chroma_test.tar.gz /app/backend/data/chroma/
# Expected: Tarball created successfully

# Verify backup contains data
tar -tzf /tmp/chroma_test.tar.gz | head
# Expected: File list displayed
```

- [ ] Automated backup script runs daily
- [ ] Backups retained for 7 days minimum
- [ ] Restore procedure documented and tested
- [ ] Off-site backup copy maintained (S3, GCS, etc.)

### ✅ Security Audit

- [ ] No hardcoded secrets in code
- [ ] All API endpoints require authentication (except health, metrics, auth)
- [ ] RBAC enforced (students cannot access professor endpoints)
- [ ] SQL injection not applicable (using MongoDB ODM)
- [ ] Rate limiting active on all endpoints
- [ ] CORS restricted to allowed origins
- [ ] HTTPS enforced (HTTP redirects to HTTPS)
- [ ] Security headers configured (CSP, HSTS, X-Frame-Options)
- [ ] Dependencies scanned for vulnerabilities:
  ```bash
  # Backend
  pip install safety
  safety check -r backend/requirements.txt
  
  # Frontend
  cd frontend && yarn audit
  ```

### ✅ Compliance & Best Practices

- [ ] User data handling complies with privacy regulations (GDPR, FERPA, etc.)
- [ ] User consent mechanism for data collection (if needed)
- [ ] Terms of Service and Privacy Policy published
- [ ] Accessibility standards met (WCAG 2.1 AA minimum)
- [ ] Documentation up to date (README, API docs, deployment guides)
- [ ] License file present and accurate

---

## Regression Testing

Run automated test suite before every deployment:

```bash
# Backend unit tests
cd /app/backend
pytest tests/ -v

# CI regression tests
pytest tests/test_sprint3.py -v

# Linting
ruff check backend/
cd frontend && yarn lint

# Type checking (if using TypeScript)
# cd frontend && yarn tsc --noEmit
```

Expected: All tests pass, no linting errors.

---

## Post-Deployment Verification

After deploying to production, verify:

- [ ] Health check returns 200 OK
- [ ] Frontend loads without errors (check browser console)
- [ ] Can login with existing account
- [ ] Can create new course
- [ ] Can upload document (end-to-end test)
- [ ] Can ask question and receive answer
- [ ] Metrics endpoint accessible
- [ ] Logs showing no errors in first 10 minutes
- [ ] SSL certificate valid (check with browser or `curl -v https://yourdomain.com`)

---

## Rollback Plan

If critical issues discovered post-deployment:

1. **Immediate Rollback** (Docker):
   ```bash
   docker-compose -f docker-compose.prod.yml down
   git checkout <previous-stable-tag>
   docker-compose -f docker-compose.prod.yml up -d
   ```

2. **Database Rollback** (if schema changed):
   ```bash
   mongorestore --drop --db classroom_rag_db /backup/mongodb/<previous-date>/classroom_rag_db/
   ```

3. **Notify Users**: Post status update on status page or via email

4. **Root Cause Analysis**: Investigate issue, fix, re-test, re-deploy

---

## Continuous Improvement

After each deployment cycle:

- [ ] Review error logs for recurring issues
- [ ] Analyze metrics for performance bottlenecks
- [ ] Gather user feedback
- [ ] Update documentation with lessons learned
- [ ] Refine rate limits based on actual usage patterns
- [ ] Optimize slow queries (MongoDB Profiler, APM tools)
- [ ] Review and update this checklist

---

## Sign-Off

**QA Tested By:** ___________________  
**Date:** ___________________  
**Deployment Approved By:** ___________________  
**Date:** ___________________  

**Notes:**
- All critical issues resolved: ☐ Yes  ☐ No (explain below)
- Known issues documented: ☐ Yes  ☐ N/A
- Rollback plan tested: ☐ Yes  ☐ No

**Additional Comments:**
```
[Add any notes about partial test results, known limitations, or planned future improvements]
```

---

**For detailed deployment instructions, see [DEPLOYMENT_PRODUCTION.md](DEPLOYMENT_PRODUCTION.md)**
