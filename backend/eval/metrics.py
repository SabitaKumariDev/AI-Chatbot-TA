"""
eval/metrics.py
---------------
Pure-function retrieval quality metrics.

All functions are deterministic, dependency-free, and independently testable.

Metrics implemented
-------------------
hit_at_k(retrieved, expected, k)    → bool
  Any expected source in top-K results?

reciprocal_rank(retrieved, expected) → float
  1 / rank of first expected source (0 if not found).

source_recall(retrieved, expected)  → float
  Fraction of expected sources found anywhere in retrieved list.

isolation_pass(retrieved, forbidden) → bool
  True if NONE of the forbidden sources appear in retrieved list.

mean_reciprocal_rank(values)        → float
  Average RR over a list of (already computed) RR values.

aggregate(results)                  → dict
  Aggregate per-example metric dicts into dataset-level summary.
"""
from typing import List, Dict, Optional


# ─── Per-example metric helpers ───────────────────────────────────────────────

def hit_at_k(
    retrieved_sources: List[str],
    expected_sources: List[str],
    k: int = 5,
) -> bool:
    """
    Return True if any expected source appears in the top-K retrieved chunks.

    Edge cases:
    - Empty expected_sources → True (nothing to find; not a failure).
    - k > len(retrieved)    → use all retrieved.
    """
    if not expected_sources:
        return True
    top_k = retrieved_sources[:k]
    return any(src in top_k for src in expected_sources)


def reciprocal_rank(
    retrieved_sources: List[str],
    expected_sources: List[str],
) -> float:
    """
    Return 1/rank of the first expected source in the retrieved list.
    Returns 0.0 if no expected source is found.
    Returns 1.0 if expected_sources is empty (trivially perfect).
    """
    if not expected_sources:
        return 1.0
    for rank, src in enumerate(retrieved_sources, start=1):
        if src in expected_sources:
            return round(1.0 / rank, 6)
    return 0.0


def source_recall(
    retrieved_sources: List[str],
    expected_sources: List[str],
) -> float:
    """
    Fraction of expected sources found anywhere in the retrieved list.
    Returns 1.0 if expected_sources is empty.
    """
    if not expected_sources:
        return 1.0
    found = sum(1 for src in expected_sources if src in retrieved_sources)
    return round(found / len(expected_sources), 6)


def isolation_pass(
    retrieved_sources: List[str],
    forbidden_sources: List[str],
) -> bool:
    """
    True if NONE of the forbidden sources appear in the retrieved list.
    Returns True trivially when forbidden_sources is empty.
    """
    if not forbidden_sources:
        return True
    return not any(src in retrieved_sources for src in forbidden_sources)


# ─── Aggregation helpers ──────────────────────────────────────────────────────

def mean_reciprocal_rank(rr_values: List[float]) -> float:
    """Compute MRR from a list of per-example reciprocal rank values."""
    if not rr_values:
        return 0.0
    return round(sum(rr_values) / len(rr_values), 6)


def aggregate(results: List[Dict]) -> Dict:
    """
    Aggregate per-example metric dicts into dataset-level summary statistics.

    Expected per-example keys (all optional/defaults to 0/False):
      hit_1, hit_5, rr, source_recall, isolation_pass, keyword_coverage,
      no_answer_correct, has_citations, overall_pass
    """
    if not results:
        return {}

    n = len(results)

    def avg(key: str, default=0.0) -> float:
        vals = [r.get(key, default) for r in results]
        numeric = [float(v) for v in vals if isinstance(v, (int, float, bool))]
        return round(sum(numeric) / len(numeric), 4) if numeric else 0.0

    rr_vals = [r.get("rr", 0.0) for r in results]

    # Per-category breakdown
    categories: Dict[str, List] = {}
    for r in results:
        cat = r.get("category", "unknown")
        categories.setdefault(cat, []).append(r)

    cat_summary = {
        cat: {
            "n": len(items),
            "pass_rate": round(sum(1 for i in items if i.get("overall_pass", False)) / len(items), 4),
            "mrr": mean_reciprocal_rank([i.get("rr", 0.0) for i in items]),
            "hit_5": round(avg("hit_5") if len(results) == n else
                           sum(1 for i in items if i.get("hit_5", False)) / len(items), 4),
        }
        for cat, items in categories.items()
    }
    # Fix per-cat hit_5
    for cat, items in categories.items():
        cat_summary[cat]["hit_5"] = round(
            sum(1 for i in items if i.get("hit_5", False)) / len(items), 4
        )

    return {
        "n_examples": n,
        "mrr": mean_reciprocal_rank(rr_vals),
        "hit_1": round(sum(1 for r in results if r.get("hit_1", False)) / n, 4),
        "hit_5": round(sum(1 for r in results if r.get("hit_5", False)) / n, 4),
        "source_recall": avg("source_recall"),
        "isolation_pass_rate": round(
            sum(1 for r in results if r.get("isolation_pass", True)) / n, 4
        ),
        "keyword_coverage": avg("keyword_coverage"),
        "no_answer_accuracy": round(
            sum(1 for r in results if r.get("no_answer_correct", True)) / n, 4
        ),
        "citation_rate": round(
            sum(1 for r in results if r.get("has_citations", False)) / n, 4
        ),
        "overall_pass_rate": round(
            sum(1 for r in results if r.get("overall_pass", False)) / n, 4
        ),
        "by_category": cat_summary,
    }
