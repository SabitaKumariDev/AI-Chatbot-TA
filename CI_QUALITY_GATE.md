# CI Quality Gate Integration

**Status**: ✅ Implemented  
**Version**: 1.0  
**Last Updated**: January 2026

---

## Overview

The ClassroomRAG CI Quality Gate automatically runs retrieval evaluation against the baseline on every code change to RAG components. This ensures that changes to retrieval, ingestion, or core RAG logic do not degrade retrieval quality.

### What It Does

1. **Triggers automatically** on pull requests and pushes affecting RAG code
2. **Seeds fixture data** (4 documents across 2 courses, 10 evaluation examples)
3. **Runs retrieval-only evaluation** (no LLM calls → fast, deterministic)
4. **Compares against baseline** (`v1_retrieval_only` by default)
5. **Fails the build** if any metric regresses beyond threshold
6. **Uploads reports** as workflow artifacts for debugging

### Key Benefits

- **Prevents silent regressions** in retrieval quality
- **Fast feedback** (~2-3 minutes per run, no LLM API calls)
- **Deterministic** (same code → same results)
- **Configurable thresholds** via `backend/eval/ci_config.yml`
- **Zero maintenance** (self-contained fixture data)

---

## How It Works

### Workflow File

`.github/workflows/eval-quality-gate.yml`

- Runs on: PRs, pushes to `main`/`develop`, manual trigger
- Services: MongoDB, Redis (ephemeral containers)
- Timeout: 10 minutes
- Artifacts: JSON and Markdown reports (30-day retention)

### Baseline

- **File**: `backend/eval/baselines/v1_retrieval_only.json`
- **Metrics**: MRR=1.0, Hit@5=1.0, Pass Rate=0.8 (10 examples, retrieval-only)
- **Created**: April 2026 against v0.9.0 codebase

### Thresholds

Defined in `backend/eval/ci_config.yml`:

| Metric                | Threshold | Description                                    |
|-----------------------|-----------|------------------------------------------------|
| `mrr`                 | 0.05      | Mean Reciprocal Rank                           |
| `hit_1`               | 0.05      | Precision@1 (top result is relevant)           |
| `hit_5`               | 0.05      | Precision@5 (relevant doc in top 5)            |
| `source_recall`       | 0.05      | Fraction of expected sources retrieved         |
| `keyword_coverage`    | 0.05      | Answer keyword coverage                        |
| `no_answer_accuracy`  | 0.10      | Correct "not found" responses (looser)         |
| `overall_pass_rate`   | 0.05      | Fraction of examples passing all checks        |
| `isolation_pass_rate` | 0.02      | Multi-tenant isolation (CRITICAL, tightest)    |

**Thresholds are absolute drops** (e.g., 0.05 = 5% drop in metric value).

---

## Running Locally

### Before Pushing Code

Always run evaluation locally before pushing changes to RAG components:

```bash
cd /app/backend

# 1. Seed fixture data (if not already seeded)
python -m eval.cli seed --email professor@classroom.edu

# 2. Run retrieval evaluation against baseline
python -m eval.cli retrieval --baseline v1_retrieval_only --log-level INFO

# Exit code 0 → no regression (safe to push)
# Exit code 1 → regression detected (fix before pushing)
```

### Check Current Baseline

```bash
cd /app/backend

# List all saved baselines
python -m eval.cli baseline list

# View baseline details
cat eval/baselines/v1_retrieval_only.json
```

### Run Full Evaluation (with LLM)

For deeper debugging (requires `EMERGENT_LLM_KEY` or OpenAI key):

```bash
cd /app/backend

# Full evaluation (retrieval + answer quality)
python -m eval.cli run --k 5 --log-level INFO

# With LLM judge (optional faithfulness scoring)
python -m eval.cli run --llm-judge
```

---

## Updating the Baseline

When you **intentionally improve retrieval quality** (e.g., upgrade embeddings, add reranking), update the baseline:

```bash
cd /app/backend

# 1. Run retrieval evaluation and capture the run ID
python -m eval.cli retrieval --k 5
# Example output: Eval run: eval_20260417_010951_cf321b85

# 2. Save the new report as the baseline
python -m eval.cli baseline save \
  --report eval/reports/eval_20260417_010951_cf321b85.json \
  --name v1_retrieval_only

# 3. Commit the updated baseline file
git add backend/eval/baselines/v1_retrieval_only.json
git commit -m "chore: update retrieval baseline after embeddings upgrade"
```

⚠️ **Important**: Only update the baseline for **intentional quality improvements**, not to "fix" a failing CI. If CI fails, fix the code regression first.

---

## Understanding CI Failures

### When CI Fails

The workflow will:
1. Exit with code 1
2. Mark the check as failed (red ❌)
3. Upload full reports to workflow artifacts
4. (On PRs) Post a comment with regression summary

### Example Failure Output

```
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Eval run: eval_20260420_143022_a1b2c3d4
N examples: 10
MRR:        0.85
Hit@5:      0.90
Hit@1:      0.75
Recall:     0.95
KW Cov:     0.30
No-Ans Acc: 0.80
Pass Rate:  0.70
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Regression: REGRESSION DETECTED: 2 metric(s) dropped beyond threshold (hit_1, overall_pass_rate).

⚠️  REGRESSION DETECTED — Exiting with code 1
```

### Debugging Regressions

1. **Download artifacts** from the failed workflow run:
   - `eval-reports` → JSON files with per-example results
   - `eval-markdown` → Markdown summary with failure analysis

2. **Identify failing examples**:
   - Look for `"overall_pass": false` in JSON report
   - Check `category`, `expected_sources`, `retrieved_sources`
   - Common causes: embedding changes, chunking changes, BM25 tuning

3. **Reproduce locally**:
   ```bash
   cd /app/backend
   python -m eval.cli seed  # ensure fixture data is fresh
   python -m eval.cli retrieval --baseline v1_retrieval_only --log-level DEBUG
   ```

4. **Run specific examples only**:
   ```bash
   python -m eval.cli retrieval --ids E001 E002 E005 --log-level DEBUG
   ```

5. **Fix the root cause**:
   - If embedding model changed → re-index fixture data or update baseline
   - If chunking changed → verify chunk quality with test documents
   - If retrieval logic changed → review HybridRetriever code

---

## CI Workflow Details

### Trigger Paths

The workflow triggers on changes to:
- `backend/rag/**` (embeddings, vector store, retriever, generator)
- `backend/eval/**` (evaluation harness itself)
- `backend/server.py` (RAG endpoints)
- `backend/tasks/**` (Celery ingestion tasks)
- `.github/workflows/eval-quality-gate.yml` (workflow file)

### Environment Variables

The workflow uses test credentials (safe for CI):
- `DB_NAME: classroom_rag_ci` (ephemeral MongoDB)
- `CHROMA_PERSIST_DIR: /tmp/chroma_ci` (ephemeral ChromaDB)
- `PROFESSOR_EMAIL: professor@classroom.edu`
- `PROFESSOR_PASSWORD: CITestPass123!`

**Secret required**:
- `EMERGENT_LLM_KEY` (GitHub repo secret) — only needed for full evaluation, not retrieval-only

### Artifacts

All reports are uploaded with 30-day retention:
- `eval-reports/eval_*.json` — Full JSON results (per-example data, metrics)
- `eval-markdown/eval_*.md` — Markdown summary (human-readable)

### Manual Trigger

You can manually trigger the workflow via GitHub Actions UI:
1. Go to **Actions** → **ClassroomRAG Quality Gate**
2. Click **Run workflow**
3. Optionally specify a different baseline name
4. Click **Run workflow**

---

## Configuration Reference

### `backend/eval/ci_config.yml`

```yaml
baseline_name: v1_retrieval_only  # Baseline for comparison

thresholds:
  mrr: 0.05                        # Metric thresholds (absolute drop)
  hit_1: 0.05
  hit_5: 0.05
  # ... (see file for full list)

eval_config:
  k: 5                             # Top-K for retrieval
  retrieval_only: true             # Skip LLM generation
  dataset: golden_dataset.json

ci:
  fail_on_regression: true         # Exit 1 on regression
  upload_reports: true             # Upload artifacts
  comment_on_pr: true              # PR comment on failure
```

### Customizing Thresholds

Edit `backend/eval/ci_config.yml` to adjust sensitivity:

- **Stricter** (catch smaller regressions): lower thresholds (e.g., 0.02)
- **Looser** (reduce false positives): higher thresholds (e.g., 0.10)
- **Per-metric tuning**: tighten `isolation_pass_rate` (0.01), loosen `no_answer_accuracy` (0.15)

⚠️ **Note**: `ci_config.yml` is for documentation. Thresholds are currently hardcoded in `backend/eval/regression.py`. Future enhancement: load thresholds from YAML.

---

## Troubleshooting

### CI Fails with "No baselines saved yet"

**Cause**: Baseline file missing from repo.

**Fix**:
```bash
cd /app/backend
python -m eval.cli seed
python -m eval.cli retrieval --k 5
python -m eval.cli baseline save --report eval/reports/eval_<run_id>.json --name v1_retrieval_only
git add eval/baselines/v1_retrieval_only.json
git commit -m "chore: add initial retrieval baseline"
```

### CI Fails with "Seed fixture data not found"

**Cause**: Seed script failed (MongoDB connection, course creation, ingestion error).

**Fix**: Check seed step logs in CI workflow. Common issues:
- MongoDB service not ready → increase health check retries
- ChromaDB permission error → verify `/tmp/chroma_ci` is writable
- Fixture .txt files missing → verify `backend/eval/data/fixtures/*.txt` exist

### CI Passes Locally but Fails in GitHub Actions

**Cause**: Environment differences (Python version, dependency versions, ChromaDB behavior).

**Fix**:
- Ensure `requirements.txt` is pinned (no `package>=1.0`)
- Check Python version (CI uses 3.11, local may differ)
- Verify fixture data is committed: `git ls-files backend/eval/data/`

### False Positives (Flaky Failures)

**Cause**: Non-deterministic behavior (BM25 scoring, ChromaDB internal state).

**Symptoms**: Same code sometimes passes, sometimes fails.

**Fix**:
- Increase thresholds slightly (e.g., 0.05 → 0.07)
- Ensure seeding is idempotent (seed script uses `update_one` with upsert)
- Run locally 3 times to confirm stability: `for i in {1..3}; do python -m eval.cli retrieval --baseline v1_retrieval_only; done`

---

## Commands Cheat Sheet

```bash
# Local development
cd /app/backend

# Seed fixture data
python -m eval.cli seed --email professor@classroom.edu

# Run retrieval evaluation (no LLM)
python -m eval.cli retrieval --baseline v1_retrieval_only

# Run full evaluation (with LLM)
python -m eval.cli run --baseline v1_retrieval_only

# Compare existing report against baseline
python -m eval.cli compare \
  --report eval/reports/eval_<run_id>.json \
  --baseline v1_retrieval_only

# Baseline management
python -m eval.cli baseline list
python -m eval.cli baseline save --report <path> --name <name>

# Run specific examples only
python -m eval.cli retrieval --ids E001 E002 E003

# Debug mode (verbose logs)
python -m eval.cli retrieval --log-level DEBUG
```

---

## Next Steps

### Recommended Enhancements

1. **Load thresholds from YAML**: Update `regression.py` to read `ci_config.yml`
2. **Per-category thresholds**: Stricter for `isolation`, looser for `no_answer`
3. **Trend analysis**: Track metrics over time (Prometheus + Grafana)
4. **Answer quality gate**: Add full evaluation (with LLM) as a separate workflow
5. **Baseline versioning**: Save multiple baselines (`v1_pre_rerank`, `v2_post_rerank`)
6. **Performance gate**: Add latency thresholds (p50, p95, p99)

### Integration with Deployment

Future: Add quality gate to deployment pipeline:
1. CI passes → deploy to staging
2. Run full evaluation on staging (with production-like load)
3. Compare staging metrics vs production baseline
4. Auto-rollback if regression detected

---

## Support

- **Evaluation harness docs**: `/app/memory/EVALUATION.md`
- **Baseline files**: `/app/backend/eval/baselines/`
- **Golden dataset**: `/app/backend/eval/data/golden_dataset.json`
- **Fixture documents**: `/app/backend/eval/data/fixtures/*.txt`
- **CI logs**: GitHub Actions → ClassroomRAG Quality Gate workflow

For questions or issues, check the evaluation test suite:
```bash
cd /app/backend
pytest tests/test_eval.py -v
```
