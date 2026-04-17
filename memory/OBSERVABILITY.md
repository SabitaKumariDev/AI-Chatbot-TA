# ClassroomRAG Observability Guide

**Version**: P2 (Structured Logging + Prometheus Metrics)  
**Added**: June 2026

---

## Overview

ClassroomRAG now ships with production-grade observability covering:
1. **Structured JSON Logging** — every log line is a parseable JSON object
2. **Request Tracing** — unique `X-Request-ID` per request, propagated to Celery jobs
3. **Prometheus Metrics** — scraped via `GET /api/metrics`
4. **RAG-specific metrics** — retrieval vs generation latency split, fallback counts
5. **Ingestion metrics** — per-stage timing, job counts, failure rates

---

## 1. Structured JSON Logging

### Format

Every log line is a single JSON object emitted to stdout:

```json
{
  "timestamp": "2026-06-15T10:23:41.123456+00:00",
  "level": "INFO",
  "logger": "server",
  "message": "rag_query",
  "request_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "user_id": "professor@classroom.edu",
  "course_id": "course-uuid-here",
  "workspace_id": "ws-uuid-here",
  "retrieval_latency_ms": 42.3,
  "generation_latency_ms": 1250.7,
  "total_latency_ms": 1310.5,
  "chunks_retrieved": 8,
  "model_name": "gpt-5.2",
  "tokens_used": 412,
  "has_results": true,
  "stream": true
}
```

### HTTP Access Log

```json
{
  "timestamp": "2026-06-15T10:23:41.500+00:00",
  "level": "INFO",
  "logger": "classrag.request",
  "message": "http_request",
  "request_id": "a1b2c3d4-...",
  "method": "POST",
  "endpoint": "/api/ask/stream",
  "status_code": 200,
  "duration_ms": 1315.2
}
```

### Ingestion Stage Log

```json
{
  "timestamp": "2026-06-15T10:25:00.001+00:00",
  "level": "INFO",
  "logger": "tasks.ingestion",
  "message": "ingestion_stage_complete",
  "job_id": "job-uuid-here",
  "request_id": "a1b2c3d4-...",
  "stage": "embedding",
  "duration_ms": 340.5
}
```

### Log Messages Reference

| `message` field        | Emitted by     | Key extra fields |
|------------------------|----------------|------------------|
| `http_request`         | middleware     | method, endpoint, status_code, duration_ms |
| `rag_query`            | /ask, /ask/stream | user_id, course_id, retrieval_latency_ms, generation_latency_ms, chunks_retrieved, tokens_used |
| `ingestion_start`      | Celery task    | job_id, request_id, input_type, course_id |
| `ingestion_stage_complete` | Celery task | job_id, stage, duration_ms, chunks_created (chunking only) |
| `ingestion_complete`   | Celery task    | job_id, chunks_created, total_duration_ms, stage_times_ms |
| `ingestion_retrying`   | Celery task    | job_id, attempt, max_retries, backoff_s, error |
| `ingestion_failed`     | Celery task    | job_id, error, retries_exhausted, total_duration_ms |

### Security: No Sensitive Data

The following are **never** logged:
- Passwords or hashed passwords
- JWT tokens
- Full document text
- API keys
- Client IP addresses (only `request_id` and `user_id` email)

---

## 2. Request Tracing

### How it works

The `RequestTracingMiddleware` (pure ASGI, streaming-safe) runs on every request:

1. Reads `X-Request-ID` header if present; otherwise generates a UUID.
2. Stores it in `contextvars` so all log calls in the same async context inherit it.
3. Injects `X-Request-ID` header into the response.
4. Stores `request_id` in the MongoDB `ingestion_jobs` document so Celery workers can include it in their logs.

### Correlating logs from the same request

```bash
# Find all log lines for a specific request
cat /var/log/supervisor/backend.out.log | grep '"request_id": "a1b2c3d4-..."'

# Find all log lines for a specific ingestion job (includes Celery worker logs)
cat /var/log/supervisor/backend.out.log | grep '"job_id": "job-uuid-here"'
```

### Testing request ID propagation

```bash
curl -s https://multi-tenant-auth-11.preview.emergentagent.com/api/health \
  -H "X-Request-ID: my-test-id-123" \
  -I | grep x-request-id
# → x-request-id: my-test-id-123
```

---

## 3. Prometheus Metrics

### Scrape Endpoint

```
GET /api/metrics
```

**Content-Type**: `text/plain; version=0.0.4; charset=utf-8`  
**Authentication**: None required (protect via network policy in production)

### Example Prometheus Config

```yaml
# prometheus.yml
global:
  scrape_interval: 15s

scrape_configs:
  - job_name: classrag
    static_configs:
      - targets: ['your-backend-host:8001']
    metrics_path: /api/metrics
```

### Running Prometheus Locally (Docker)

```bash
# 1. Create prometheus.yml (see above)
# 2. Run Prometheus
docker run -d \
  -p 9090:9090 \
  -v $(pwd)/prometheus.yml:/etc/prometheus/prometheus.yml \
  prom/prometheus

# 3. Open http://localhost:9090
# 4. Query: classrag_http_requests_total
```

---

## 4. Metrics Reference

### HTTP Metrics

| Metric | Type | Labels | Description |
|--------|------|--------|-------------|
| `classrag_http_requests_total` | Counter | endpoint, method, status_code | Total HTTP requests |
| `classrag_http_request_duration_seconds` | Histogram | endpoint, method | Request duration |
| `classrag_http_errors_total` | Counter | endpoint, error_type | 4xx/5xx errors |

### Rate Limiting Metrics

| Metric | Type | Labels | Description |
|--------|------|--------|-------------|
| `classrag_rate_limit_hits_total` | Counter | endpoint_class, scope | 429 responses (scope: ip or user) |

### RAG Query Metrics

| Metric | Type | Labels | Description |
|--------|------|--------|-------------|
| `classrag_rag_queries_total` | Counter | has_course, has_results, stream | Total RAG queries |
| `classrag_rag_retrieval_duration_seconds` | Histogram | has_course | Vector + BM25 retrieval latency |
| `classrag_rag_generation_duration_seconds` | Histogram | model | LLM generation latency |
| `classrag_rag_total_duration_seconds` | Histogram | stream | End-to-end query latency |
| `classrag_rag_chunks_retrieved` | Histogram | (none) | Chunks returned per query |
| `classrag_rag_fallback_total` | Counter | reason | Fallback responses (empty_retrieval, no_course, model_error, timeout) |

### Ingestion Metrics (MongoDB-derived, scraped at query time)

| Metric | Type | Labels | Description |
|--------|------|--------|-------------|
| `classrag_ingestion_jobs_total` | Gauge | status, input_type | Job counts by status |
| `classrag_ingestion_job_avg_duration_ms` | Gauge | input_type | Avg job duration in ms |
| `classrag_documents_per_course` | Gauge | course_id | Indexed documents per course |
| `classrag_query_logs_total` | Gauge | (none) | Total logged queries |
| `classrag_query_not_found_total` | Gauge | (none) | Queries where no answer found |

---

## 5. Debugging Guide

### Slow RAG queries

```promql
# 95th percentile retrieval latency (is retrieval the bottleneck?)
histogram_quantile(0.95, rate(classrag_rag_retrieval_duration_seconds_bucket[5m]))

# 95th percentile generation latency (is LLM the bottleneck?)
histogram_quantile(0.95, rate(classrag_rag_generation_duration_seconds_bucket[5m]))

# Compare: if retrieval_p95 > 200ms → ChromaDB performance issue
# Compare: if generation_p95 > 10s → LLM timeout / rate limit
```

### Poor retrieval quality

```promql
# Fallback rate (empty retrievals)
rate(classrag_rag_fallback_total{reason="empty_retrieval"}[5m])

# Queries with no results vs total
rate(classrag_rag_queries_total{has_results="false"}[5m])
  / rate(classrag_rag_queries_total[5m])
```

### Ingestion failures

```promql
# Failed job count
classrag_ingestion_jobs_total{status="failed"}

# Retry count (retrying = currently in retry cycle)
classrag_ingestion_jobs_total{status="retrying"}
```

**Log-based investigation**:
```bash
# Find all failed ingestion logs
grep '"message": "ingestion_failed"' /var/log/supervisor/backend.out.log | python3 -c "
import sys, json
for line in sys.stdin:
    try:
        obj = json.loads(line)
        if obj.get('message') == 'ingestion_failed':
            print(f\"job={obj['job_id']} error={obj['error']}\")
    except: pass
"
```

### Rate limit spikes

```promql
# 429 rate by endpoint class
rate(classrag_rate_limit_hits_total[5m])

# Who's being rate limited (ip vs user)?
classrag_rate_limit_hits_total{scope="ip"}   # brute force / scraper
classrag_rate_limit_hits_total{scope="user"} # heavy user
```

### High error rates

```promql
# Error rate by endpoint
rate(classrag_http_errors_total[5m])

# 5xx rate (server errors)
rate(classrag_http_errors_total{error_type="server_error"}[5m])
```

---

## 6. Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `LOG_LEVEL` | `INFO` | Logging verbosity (DEBUG/INFO/WARNING/ERROR) |

---

## 7. Architecture Notes

- **In-process metrics** (HTTP, RAG, rate limits): tracked via `prometheus_client` in the FastAPI process.
- **Celery job metrics** (job counts, durations): derived from MongoDB aggregation at scrape time. This avoids cross-process metrics state complexity.
- **Request ID propagation**: stored in MongoDB job document at enqueue time; Celery workers read it for log correlation.
- **Streaming safety**: `RequestTracingMiddleware` is a pure ASGI middleware that wraps only the `send` callable — SSE streams are fully preserved.
