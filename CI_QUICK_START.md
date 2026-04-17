# CI Quality Gate - Quick Start Guide

## For Developers: Before Pushing Code

### Step 1: Run Evaluation Locally

```bash
cd /app/backend

# Seed fixture data (first time only)
python -m eval.cli seed

# Run retrieval evaluation
python -m eval.cli retrieval --baseline v1_retrieval_only
```

**Expected output** (no regression):
```
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Eval run: eval_20260420_143022_a1b2c3d4
N examples: 10
MRR:        1.00
Hit@5:      1.00
Hit@1:      1.00
Recall:     1.00
Pass Rate:  0.80
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Regression: No regression. Metrics are stable vs baseline.
```

✅ **Exit code 0** → Safe to push  
❌ **Exit code 1** → Fix regression before pushing

---

## What If CI Fails?

### Option 1: Fix the Regression

1. Download CI artifacts (JSON/Markdown reports)
2. Identify failing examples in the report
3. Fix the root cause (chunking, retrieval, embeddings)
4. Re-run locally: `python -m eval.cli retrieval --baseline v1_retrieval_only`
5. Push the fix

### Option 2: Update Baseline (Intentional Improvement Only)

If you **intentionally improved retrieval** (e.g., better embeddings):

```bash
cd /app/backend

# Run evaluation
python -m eval.cli retrieval --k 5

# Save as new baseline
python -m eval.cli baseline save \
  --report eval/reports/eval_<run_id>.json \
  --name v1_retrieval_only

# Commit updated baseline
git add eval/baselines/v1_retrieval_only.json
git commit -m "chore: update baseline after retrieval improvement"
```

⚠️ **Only do this for real improvements, not to bypass CI.**

---

## Common Scenarios

### "I changed chunking logic"

**Impact**: Medium risk (may affect retrieval)  
**Action**: Run eval before pushing  
**Expectation**: MRR/Hit@5 should stay stable or improve

### "I refactored retriever code"

**Impact**: High risk (core RAG component)  
**Action**: MUST run eval before pushing  
**Expectation**: All metrics should be identical (refactor = behavior-preserving)

### "I changed frontend only"

**Impact**: Zero risk  
**Action**: CI won't trigger (frontend not in trigger paths)  
**Expectation**: N/A

### "I upgraded embedding model"

**Impact**: High risk (requires re-indexing + baseline update)  
**Action**:
1. Re-seed fixture data: `python -m eval.cli seed`
2. Run eval: `python -m eval.cli retrieval`
3. Update baseline if improved: `python -m eval.cli baseline save --report <path> --name v1_retrieval_only`
4. Commit baseline change

---

## Debugging Tips

### View Per-Example Results

```bash
cd /app/backend

# Run with verbose logs
python -m eval.cli retrieval --log-level DEBUG

# Run specific examples only
python -m eval.cli retrieval --ids E001 E002 E005
```

### Check What Changed

```bash
# Compare current code vs baseline commit
git diff HEAD backend/rag/

# View recent commits affecting RAG
git log --oneline backend/rag/ backend/eval/
```

### Test Retrieval Manually

```python
# backend/test_retrieval.py
from eval.runner import create_runner_from_env
from eval.dataset import EvalDataset

runner = create_runner_from_env()
dataset = EvalDataset.load()
example = dataset.examples[0]

# Run single example
result = await runner.run_single(
    example=example,
    course_id="<course_id>",
    k=5
)
print(result)
```

---

## Contact

- **CI failing unexpectedly?** Check `/app/CI_QUALITY_GATE.md` (full docs)
- **Need to adjust thresholds?** Edit `backend/eval/ci_config.yml`
- **Baseline missing?** Run seed + save baseline (see above)
