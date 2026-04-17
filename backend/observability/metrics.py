"""
Prometheus metrics registry for ClassroomRAG.

All metrics use the 'classrag_' prefix for clear namespace scoping.

Label cardinality policy
------------------------
Labels are deliberately low-cardinality.  We NEVER use emails, full UUIDs,
or free-form strings as label values.  Boolean flags are expressed as
lowercase "true" / "false" strings.

Metric groups
-------------
  HTTP         - per-endpoint request counts, latency histograms, error counts
  Rate Limits  - 429 hits by endpoint class and scope (ip / user)
  RAG Queries  - retrieval latency, generation latency, end-to-end latency,
                 chunks retrieved, fallback reasons
  Ingestion    - job counts and durations are exposed via MongoDB aggregation
                 at scrape time in the /api/metrics endpoint handler
                 (Celery runs in a separate process; in-process counters there
                 would not be visible in the FastAPI metrics endpoint)
"""

from prometheus_client import Counter, Histogram

# ── HTTP ──────────────────────────────────────────────────────────────────────

http_requests_total = Counter(
    "classrag_http_requests_total",
    "Total HTTP requests received",
    ["endpoint", "method", "status_code"],
)

http_request_duration_seconds = Histogram(
    "classrag_http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["endpoint", "method"],
    buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0],
)

http_errors_total = Counter(
    "classrag_http_errors_total",
    "HTTP 4xx/5xx responses by endpoint and error_type",
    ["endpoint", "error_type"],  # error_type: client_error | server_error
)

# ── Rate Limiting ─────────────────────────────────────────────────────────────

rate_limit_hits_total = Counter(
    "classrag_rate_limit_hits_total",
    "Number of rate-limited (HTTP 429) responses",
    ["endpoint_class", "scope"],  # scope: ip | user
)

# ── RAG Queries ───────────────────────────────────────────────────────────────

rag_queries_total = Counter(
    "classrag_rag_queries_total",
    "Total RAG queries processed",
    ["has_course", "has_results", "stream"],  # boolean strings: "true" / "false"
)

rag_retrieval_duration_seconds = Histogram(
    "classrag_rag_retrieval_duration_seconds",
    "Hybrid-retrieval (vector + BM25) latency in seconds",
    ["has_course"],
    buckets=[0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.0],
)

rag_generation_duration_seconds = Histogram(
    "classrag_rag_generation_duration_seconds",
    "LLM generation latency in seconds",
    ["model"],
    buckets=[0.1, 0.5, 1.0, 2.5, 5.0, 10.0, 20.0, 30.0, 60.0],
)

rag_total_duration_seconds = Histogram(
    "classrag_rag_total_duration_seconds",
    "End-to-end RAG query latency (retrieval + generation + overhead) in seconds",
    ["stream"],
    buckets=[0.1, 0.5, 1.0, 2.5, 5.0, 10.0, 20.0, 30.0, 60.0, 120.0],
)

rag_chunks_retrieved = Histogram(
    "classrag_rag_chunks_retrieved",
    "Number of context chunks retrieved per query",
    [],
    buckets=[0, 1, 2, 3, 4, 5, 6, 7, 8, 10, 12, 16],
)

rag_fallback_total = Counter(
    "classrag_rag_fallback_total",
    "Times RAG returned a fallback (non-answer) response",
    ["reason"],  # empty_retrieval | no_course | model_error | timeout
)
