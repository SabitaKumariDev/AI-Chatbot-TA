# ClassroomRAG Evaluation Harness

Comprehensive evaluation framework for RAG retrieval quality, answer quality, and multi-tenant isolation.

---

## Quick Start

```bash
cd /app/backend

# 1. Seed fixture data (first time)
python -m eval.cli seed

# 2. Run retrieval evaluation
python -m eval.cli retrieval --k 5

# 3. Run with baseline comparison (for CI)
python -m eval.cli retrieval --baseline v1_retrieval_only
```

---

## Directory Structure

```
eval/
├── __init__.py
├── cli.py                   # Command-line interface
├── runner.py                # Evaluation orchestrator
├── dataset.py               # Golden dataset schema and loader
├── metrics.py               # Retrieval metrics (Hit@K, MRR, recall)
├── answer_eval.py           # Answer quality scoring
├── regression.py            # Baseline comparison and regression detection
├── reporter.py              # JSON and Markdown report generation
├── seed_eval_data.py        # Fixture data seeder
├── ci_config.yml            # CI configuration (thresholds, baseline)
├── data/
│   ├── golden_dataset.json  # 10 evaluation examples
│   ├── manifest.json        # course_ref → course_id mapping (created by seed)
│   └── fixtures/            # 4 sample .txt documents for seeding
│       ├── ml_fundamentals.txt
│       ├── neural_networks.txt
│       ├── model_evaluation.txt
│       └── history_of_computing.txt
├── baselines/
│   └── v1_retrieval_only.json  # Current baseline (MRR=1.0, Hit@5=1.0)
└── reports/
    └── eval_*.{json,md}     # Generated evaluation reports
```

---

## CLI Commands

### Seed Fixture Data

```bash
python -m eval.cli seed [--email professor@classroom.edu]
```

Creates:
- 1 workspace (`Eval Workspace`)
- 2 courses (`ML Fundamentals EVAL`, `History of Computing EVAL`)
- 4 documents ingested into ChromaDB
- `manifest.json` with course_ref → course_id mapping

### Run Retrieval Evaluation

```bash
python -m eval.cli retrieval \
  [--k 5] \
  [--baseline v1_retrieval_only] \
  [--ids E001 E002] \
  [--report-dir eval/reports] \
  [--log-level INFO]
```

- **Retrieval-only**: No LLM calls (fast, deterministic)
- **Exit code 0**: No regression
- **Exit code 1**: Regression detected (fails CI)

### Run Full Evaluation

```bash
python -m eval.cli run \
  [--k 5] \
  [--llm-judge] \
  [--baseline v1_retrieval_only] \
  [--ids E001 E002]
```

- **Full pipeline**: Retrieval + answer generation
- **Requires**: `EMERGENT_LLM_KEY` or OpenAI key
- **Slower**: ~30-60 seconds (includes LLM calls)

### Compare Reports

```bash
python -m eval.cli compare \
  --report eval/reports/eval_<run_id>.json \
  --baseline v1_retrieval_only
```

### Manage Baselines

```bash
# List saved baselines
python -m eval.cli baseline list

# Save a report as baseline
python -m eval.cli baseline save \
  --report eval/reports/eval_<run_id>.json \
  --name v1_retrieval_only
```

---

## Golden Dataset

**File**: `data/golden_dataset.json`  
**Examples**: 10  
**Categories**: factual, multi_chunk, citation, no_answer, isolation

### Example Structure

```json
{
  "eval_id": "E001",
  "category": "factual",
  "difficulty": "easy",
  "course_ref": "ml_course",
  "question": "What is supervised learning?",
  "expected_source_filenames": ["ml_fundamentals.txt"],
  "forbidden_source_filenames": ["history_of_computing.txt"],
  "expected_answer_points": ["labeled data", "input-output pairs"],
  "expected_answer_behavior": "answer"
}
```

### Categories

- **factual**: Single-fact questions (expected: 1 source)
- **multi_chunk**: Multi-hop questions (expected: 2+ sources)
- **citation**: Requires explicit citations in answer
- **no_answer**: Expected answer: "Not found" (no sources available)
- **isolation**: Cross-course query (expected: no forbidden sources)

---

## Metrics

### Retrieval Metrics

| Metric             | Description                                      | Range  |
|--------------------|--------------------------------------------------|--------|
| `hit_1`            | Top-1 result contains expected source           | 0–1    |
| `hit_5`            | Top-5 results contain expected source           | 0–1    |
| `mrr`              | Mean Reciprocal Rank (position of first match)  | 0–1    |
| `source_recall`    | Fraction of expected sources retrieved          | 0–1    |
| `isolation_pass_rate` | No forbidden sources retrieved (multi-tenant) | 0–1    |

### Answer Quality Metrics

| Metric                | Description                                   | Range  |
|-----------------------|-----------------------------------------------|--------|
| `keyword_coverage`    | Fraction of expected keywords in answer       | 0–1    |
| `no_answer_accuracy`  | Correctly says "not found" when expected      | 0–1    |
| `citation_rate`       | Fraction of answers with citations            | 0–1    |
| `llm_judge_score`     | LLM faithfulness score (optional, slow)       | 0–1    |

### Overall

| Metric             | Description                                      |
|--------------------|--------------------------------------------------|
| `overall_pass_rate`| Fraction of examples passing all checks         |

---

## Baselines

### `v1_retrieval_only`

- **Created**: April 2026
- **Codebase**: v0.9.0 (P3 complete)
- **Metrics**:
  - MRR: 1.0
  - Hit@5: 1.0
  - Hit@1: 1.0
  - Source Recall: 1.0
  - Isolation: 1.0 (100% pass rate)
  - Overall Pass Rate: 0.8 (8/10 examples pass)

### Updating Baselines

Only update when **intentionally improving retrieval**:
- Embeddings upgrade (e.g., all-MiniLM → bge-large)
- Retrieval algorithm change (e.g., adding reranking)
- Chunking optimization

**Never** update baseline to "fix" a failing CI. Fix the code regression instead.

---

## CI Integration

**Workflow**: `.github/workflows/eval-quality-gate.yml`

### Triggers

- Pull requests affecting `backend/rag/`, `backend/eval/`, `backend/tasks/`
- Pushes to `main`, `develop`
- Manual dispatch

### Behavior

1. Seed fixture data (ephemeral MongoDB + ChromaDB)
2. Run retrieval evaluation (k=5)
3. Compare against `v1_retrieval_only` baseline
4. **Exit code 1** if regression → fail build
5. Upload JSON/Markdown reports as artifacts
6. (On PR) Post comment if regression detected

### Thresholds

Defined in `regression.py` (`DEFAULT_THRESHOLDS`):
- Most metrics: 0.05 (5% drop tolerance)
- `isolation_pass_rate`: 0.02 (very strict, security-critical)
- `no_answer_accuracy`: 0.10 (looser, noisier metric)

### Local Testing

**Before pushing code**:
```bash
cd /app/backend
python -m eval.cli retrieval --baseline v1_retrieval_only
# Exit code 0 → safe to push
# Exit code 1 → fix regression first
```

---

## Reports

### JSON Report

**File**: `reports/eval_<run_id>.json`

Full evaluation results:
- Run metadata (timestamp, config, dataset version)
- Per-example results (retrieved sources, metrics, pass/fail)
- Summary statistics (aggregated metrics)
- Regression comparison (if baseline specified)

### Markdown Report

**File**: `reports/eval_<run_id>.md`

Human-readable summary:
- Metric summary table
- Per-category breakdown
- Failure analysis (failing examples with details)
- Regression section (if baseline specified)

---

## Troubleshooting

### "No baselines saved yet"

**Cause**: `baselines/v1_retrieval_only.json` missing.

**Fix**:
```bash
cd /app/backend
python -m eval.cli seed
python -m eval.cli retrieval --k 5
python -m eval.cli baseline save \
  --report eval/reports/eval_<run_id>.json \
  --name v1_retrieval_only
```

### "Seed fixture data not found"

**Cause**: `manifest.json` missing (seed not run).

**Fix**:
```bash
cd /app/backend
python -m eval.cli seed
```

### Regression detected but code unchanged

**Cause**: Non-deterministic behavior (rare with retrieval-only).

**Fix**:
- Run locally 3 times to confirm stability
- Check for external changes (MongoDB state, ChromaDB internal state)
- Increase thresholds slightly if truly flaky (last resort)

---

## Documentation

- **Complete guide**: `/app/CI_QUALITY_GATE.md`
- **Quick start**: `/app/CI_QUICK_START.md`
- **Implementation summary**: `/app/P5_CI_IMPLEMENTATION_SUMMARY.md`
- **Evaluation harness docs**: `/app/memory/EVALUATION.md`
- **PRD**: `/app/memory/PRD.md` (P3 + P5 sections)

---

## Testing

Run the evaluation test suite:
```bash
cd /app/backend
pytest tests/test_eval.py -v
```

84 tests covering:
- Dataset loading and validation
- Retrieval metrics (Hit@K, MRR, recall)
- Answer quality scoring
- Regression comparison
- Report generation
- CLI commands

---

## Support

Questions? Issues?
- Check `/app/CI_QUALITY_GATE.md` for detailed troubleshooting
- Review existing test reports: `eval/reports/`
- Examine baseline: `eval/baselines/v1_retrieval_only.json`
- Run with debug logs: `--log-level DEBUG`
