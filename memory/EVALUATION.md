# ClassroomRAG — Evaluation Harness

**Version**: 1.0  
**Module**: `/app/backend/eval/`  
**Last Updated**: 2026-02-15

---

## Overview

The P3 Evaluation Harness provides a practical, reproducible framework to measure RAG retrieval quality and answer faithfulness over time.  It runs against the **real pipeline** (ChromaDB + BM25 + OpenAI GPT) — no mocked shortcuts.

**Key capabilities:**
- 10-example golden dataset covering 5 evaluation categories
- Retrieval metrics: Hit@K, MRR, Source Recall
- Answer quality metrics: keyword coverage, no-answer accuracy, citation presence
- Optional LLM-based faithfulness judge
- Baseline storage and regression detection (configurable thresholds)
- JSON + Markdown reports
- CLI and REST API interfaces

---

## Dataset Schema

Dataset file: `/app/backend/eval/data/golden_dataset.json`

**Format: JSON** — chosen because:
1. Native Python support (no extra dependency)
2. Strict typing — no YAML implicit type coercion
3. Git-diff friendly with consistent formatting
4. Machine-readable for CI pipelines
5. Pydantic schema validation included

### Example Schema

```json
{
  "version": "1.0",
  "examples": [
    {
      "eval_id": "E001",
      "category": "factual",
      "difficulty": "easy",
      "course_ref": "eval_ml_fundamentals",
      "question": "What is gradient descent and how does it work?",
      "expected_source_filenames": ["ml_fundamentals.txt"],
      "forbidden_source_filenames": [],
      "expected_answer_points": ["optimization", "loss", "parameters", "learning rate"],
      "expected_answer_behavior": "answer",
      "tags": ["optimization", "training"],
      "notes": "Factual retrieval from Chapter 3."
    }
  ]
}
```

### Field Reference

| Field | Type | Description |
|-------|------|-------------|
| `eval_id` | str | Unique identifier (e.g. "E001") |
| `category` | enum | `factual`, `multi_chunk`, `citation`, `no_answer`, `isolation` |
| `difficulty` | enum | `easy`, `medium`, `hard` |
| `course_ref` | str | Human-readable course reference resolved via `manifest.json` |
| `question` | str | The evaluation question |
| `expected_source_filenames` | list[str] | Filenames that SHOULD appear in top-K retrieved chunks |
| `forbidden_source_filenames` | list[str] | Filenames that MUST NOT appear (isolation tests) |
| `expected_answer_points` | list[str] | Keywords/phrases expected in the generated answer |
| `expected_answer_behavior` | enum | `"answer"` (expect real answer) or `"no_answer"` (expect not-found) |
| `tags` | list[str] | Optional tags for filtering |
| `notes` | str | Human-readable explanation |

### Categories

| Category | Description | Pass Condition |
|----------|-------------|----------------|
| `factual` | Single-document factual lookup | `hit@5 = True` AND correct no-answer behavior |
| `multi_chunk` | Multi-document reasoning | `source_recall ≥ 0.5` AND correct no-answer behavior |
| `citation` | Citation-sensitive questions | Same as factual; `has_citations` tracked |
| `no_answer` | Questions not in course materials | `no_answer_correct = True` |
| `isolation` | Cross-course boundary tests | `isolation_pass = True` (forbidden sources absent) AND `no_answer_correct` |

---

## How to Add New Eval Cases

1. Open `/app/backend/eval/data/golden_dataset.json`
2. Add a new entry to the `examples` array following the schema above
3. Choose an `eval_id` that doesn't already exist (e.g. "E011")
4. Set `course_ref` to an existing course reference in `manifest.json`:
   - `"eval_ml_fundamentals"` — the seeded ML course
   - `"eval_history_course"` — the seeded History course (for isolation tests)
   - Or create a new fixture + course in `seed_eval_data.py`

**Adding new fixture documents:**
1. Place the `.txt` file in `/app/backend/eval/data/fixtures/`
2. Add the filename to `ML_FIXTURE_FILES` or `HISTORY_FIXTURE_FILES` in `seed_eval_data.py`
3. Re-run `python -m eval.cli seed` to ingest the new file

---

## How to Run Evaluations

### Prerequisites

```bash
# Ensure eval fixture data is seeded first (one-time setup)
cd /app/backend
python -m eval.cli seed
```

### Full Evaluation (Retrieval + Answer Quality)

```bash
cd /app/backend
python -m eval.cli run
```

Output:
- JSON report: `eval/reports/eval_<run_id>.json`
- Markdown report: `eval/reports/eval_<run_id>.md`
- Summary printed to stdout

### Retrieval-Only Evaluation (No LLM calls)

```bash
python -m eval.cli retrieval
```

Faster — skips answer generation, computes only retrieval metrics.

### Run Specific Examples

```bash
python -m eval.cli run --ids E001 E002 E003
```

### With LLM Faithfulness Judge (Optional)

```bash
python -m eval.cli run --llm-judge
```

Requires `EMERGENT_LLM_KEY` or `OPENAI_API_KEY` in environment.

### Custom K value

```bash
python -m eval.cli run --k 10
```

### Compare Against Baseline at Run Time

```bash
python -m eval.cli run --baseline v1
```

---

## How to Set / Update a Baseline

### Save a baseline

```bash
# After running an evaluation:
python -m eval.cli baseline save \
  --report eval/reports/eval_<run_id>.json \
  --name v1
```

### List saved baselines

```bash
python -m eval.cli baseline list
```

### Compare two runs

```bash
python -m eval.cli compare \
  --report eval/reports/eval_<new_run_id>.json \
  --baseline v1
```

Exits with code `1` if regressions are detected — useful for CI gates.

---

## Regression Thresholds

Defaults in `eval/regression.py`:

| Metric | Threshold (max allowed drop) |
|--------|------------------------------|
| MRR | 0.05 (5%) |
| Hit@1 | 0.05 |
| Hit@5 | 0.05 |
| Source Recall | 0.05 |
| Keyword Coverage | 0.05 |
| No-Answer Accuracy | 0.10 (10%) |
| Overall Pass Rate | 0.05 |
| Isolation Pass Rate | 0.02 (2% — very sensitive) |

Override thresholds by passing a custom dict to `compare_against_baseline()`.

---

## REST API

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/eval/seed` | Seed fixture data |
| `GET` | `/api/eval/dataset` | Retrieve golden dataset |
| `POST` | `/api/eval/run` | Run evaluation |
| `GET` | `/api/eval/baselines` | List baselines |
| `GET` | `/api/eval/baselines/{name}` | Get a baseline |
| `POST` | `/api/eval/baselines/{name}` | Save report as baseline |
| `POST` | `/api/eval/compare` | Compare report vs baseline |

### Example: Run via API

```bash
# Seed
curl -X POST "$API_URL/api/eval/seed"

# Run retrieval-only evaluation
curl -X POST "$API_URL/api/eval/run" \
  -H "Content-Type: application/json" \
  -d '{"retrieval_only": true, "k": 5}'

# Save as baseline
curl -X POST "$API_URL/api/eval/baselines/v1" \
  -H "Content-Type: application/json" \
  -d '{"report": <paste_report_json>}'
```

---

## Metrics Reference

### Retrieval Metrics

| Metric | Formula | Range |
|--------|---------|-------|
| **Hit@K** | 1 if any expected source in top-K, else 0 | {0, 1} |
| **MRR** | Mean of 1/rank(first expected source) across queries | [0, 1] |
| **Source Recall** | (found expected sources) / (total expected sources) | [0, 1] |
| **Isolation Pass** | 1 if no forbidden sources in retrieved, else 0 | {0, 1} |

### Answer Quality Metrics

| Metric | Method | Range |
|--------|--------|-------|
| **Keyword Coverage** | Fraction of expected_answer_points found in answer text (case-insensitive substring) | [0, 1] |
| **No-Answer Accuracy** | Correct detection of "not found" vs real answer | {0, 1} |
| **Citation Presence** | Whether [N] citation markers appear in answer | {0, 1} |
| **LLM Judge Score** | Optional GPT scoring of faithfulness-to-context | [0, 1] |

### Limitations

1. **Keyword coverage is coarse** — substring matching may produce false positives for short keywords. Multi-word phrases are more reliable.
2. **No-answer phrase list** — is a curated set; edge-case phrasing may be missed.
3. **LLM judge** — adds cost, latency, and non-determinism. Use sparingly for spot-checks.
4. **Source filename matching** — relies on exact filename strings from ChromaDB metadata. If filenames differ (renamed fixture), update expected_source_filenames.
5. **Golden dataset is small (10 examples)** — sufficient for catching major regressions but not for statistically robust measurement. Expand over time.

---

## File Structure

```
/app/backend/eval/
├── __init__.py
├── dataset.py              # Dataset loading + Pydantic schema
├── metrics.py              # Hit@K, MRR, recall (pure functions)
├── answer_eval.py          # Answer quality scoring
├── regression.py           # Baseline storage + regression comparison
├── reporter.py             # JSON + Markdown report generation
├── runner.py               # Evaluation orchestrator
├── cli.py                  # Command-line interface
├── seed_eval_data.py       # Fixture seeder
├── data/
│   ├── golden_dataset.json # Golden Q&A examples
│   ├── manifest.json       # course_ref → course_id (generated by seed)
│   └── fixtures/
│       ├── ml_fundamentals.txt
│       ├── neural_networks.txt
│       ├── model_evaluation.txt
│       └── history_of_computing.txt
├── baselines/              # Saved baseline JSON files
└── reports/                # Output reports (JSON + Markdown)
```
