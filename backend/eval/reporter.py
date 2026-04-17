"""
eval/reporter.py
----------------
Generate JSON and Markdown evaluation reports.

Both formats contain:
  - Run metadata (dataset version, timestamp, config)
  - Summary metrics (MRR, Hit@K, keyword coverage, pass rate, etc.)
  - Per-question results (retrieval hits, answer scores, pass/fail)
  - Common failure types (categorized)
  - Regression summary (if a comparison was performed)
"""
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)


def build_report(
    run_id: str,
    dataset_version: str,
    results: List[Dict],
    summary: Dict,
    regression: Optional[Dict] = None,
    config: Optional[Dict] = None,
) -> Dict:
    """
    Assemble a full evaluation report dict.

    Parameters
    ----------
    run_id          : Unique run identifier.
    dataset_version : Version string from the golden dataset.
    results         : Per-example result dicts from runner.
    summary         : Aggregated metrics dict from metrics.aggregate().
    regression      : Optional regression comparison dict.
    config          : Runner configuration dict (k, use_llm_judge, etc.).

    Returns
    -------
    Report dict suitable for JSON serialisation.
    """
    return {
        "run_id": run_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "dataset_version": dataset_version,
        "config": config or {},
        "summary": summary,
        "failure_analysis": _analyze_failures(results),
        "per_example": results,
        "regression": regression,
    }


def save_json_report(report: Dict, output_dir: str, run_id: str) -> Path:
    """Write the report as a JSON file and return the path."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{run_id}.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, default=str)
    logger.info("JSON report saved: %s", path)
    return path


def save_markdown_report(report: Dict, output_dir: str, run_id: str) -> Path:
    """Write the report as a Markdown file and return the path."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{run_id}.md"
    md = _render_markdown(report)
    with open(path, "w", encoding="utf-8") as f:
        f.write(md)
    logger.info("Markdown report saved: %s", path)
    return path


# ─── Failure analysis ─────────────────────────────────────────────────────────

def _analyze_failures(results: List[Dict]) -> Dict:
    """Categorize failed examples into common failure types."""
    retrieval_miss = []
    wrong_no_answer = []
    low_keyword_cov = []
    isolation_fail = []
    fallback_hit = []

    for r in results:
        eid = r.get("eval_id", "?")
        if not r.get("hit_5", True) and r.get("expected_sources"):
            retrieval_miss.append(eid)
        if not r.get("no_answer_correct", True):
            wrong_no_answer.append(eid)
        if r.get("keyword_coverage", 1.0) < 0.5 and r.get("expected_answer_behavior") == "answer":
            low_keyword_cov.append(eid)
        if not r.get("isolation_pass", True):
            isolation_fail.append(eid)
        if r.get("is_fallback", False):
            fallback_hit.append(eid)

    return {
        "retrieval_miss": retrieval_miss,
        "wrong_no_answer_behavior": wrong_no_answer,
        "low_keyword_coverage": low_keyword_cov,
        "isolation_failures": isolation_fail,
        "fallback_responses": fallback_hit,
    }


# ─── Markdown rendering ───────────────────────────────────────────────────────

def _render_markdown(report: Dict) -> str:
    lines: List[str] = []

    lines.append(f"# ClassroomRAG Evaluation Report")
    lines.append(f"")
    lines.append(f"**Run ID**: `{report.get('run_id', 'unknown')}`  ")
    lines.append(f"**Timestamp**: {report.get('timestamp', 'unknown')}  ")
    lines.append(f"**Dataset version**: {report.get('dataset_version', 'unknown')}  ")
    cfg = report.get("config", {})
    if cfg:
        lines.append(f"**Config**: k={cfg.get('k', 5)}, "
                     f"retrieval_only={cfg.get('retrieval_only', False)}, "
                     f"llm_judge={cfg.get('use_llm_judge', False)}  ")
    lines.append("")

    # Summary metrics
    s = report.get("summary", {})
    lines.append("## Summary Metrics")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("|--------|-------|")
    lines.append(f"| **MRR** | {s.get('mrr', 'n/a')} |")
    lines.append(f"| **Hit@1** | {s.get('hit_1', 'n/a')} |")
    lines.append(f"| **Hit@5** | {s.get('hit_5', 'n/a')} |")
    lines.append(f"| **Source Recall** | {s.get('source_recall', 'n/a')} |")
    lines.append(f"| **Keyword Coverage** | {s.get('keyword_coverage', 'n/a')} |")
    lines.append(f"| **No-Answer Accuracy** | {s.get('no_answer_accuracy', 'n/a')} |")
    lines.append(f"| **Isolation Pass Rate** | {s.get('isolation_pass_rate', 'n/a')} |")
    lines.append(f"| **Overall Pass Rate** | {s.get('overall_pass_rate', 'n/a')} |")
    lines.append(f"| **N Examples** | {s.get('n_examples', 'n/a')} |")
    lines.append("")

    # Per-category breakdown
    by_cat = s.get("by_category", {})
    if by_cat:
        lines.append("## By Category")
        lines.append("")
        lines.append("| Category | N | Pass Rate | MRR | Hit@5 |")
        lines.append("|----------|---|-----------|-----|-------|")
        for cat, stats in sorted(by_cat.items()):
            lines.append(
                f"| {cat} | {stats.get('n')} | {stats.get('pass_rate')} | "
                f"{stats.get('mrr')} | {stats.get('hit_5')} |"
            )
        lines.append("")

    # Regression summary
    reg = report.get("regression")
    if reg:
        lines.append("## Regression Summary")
        lines.append("")
        status_icon = "🔴" if reg.get("has_regression") else "🟢"
        lines.append(f"{status_icon} **{reg.get('summary', '')}**")
        lines.append("")
        bi = reg.get("baseline_info", {})
        lines.append(f"Baseline: `{bi.get('name', 'unknown')}` (saved {bi.get('saved_at', 'unknown')})")
        lines.append("")

        regressions = reg.get("regressions", [])
        if regressions:
            lines.append("### Regressions Detected")
            lines.append("")
            lines.append("| Metric | Baseline | Current | Delta | Severity |")
            lines.append("|--------|----------|---------|-------|----------|")
            for r in regressions:
                lines.append(
                    f"| {r['metric']} | {r['baseline']} | {r['current']} | "
                    f"{r['delta']:+.4f} | {r.get('severity', 'medium')} |"
                )
            lines.append("")

        improvements = reg.get("improvements", [])
        if improvements:
            lines.append("### Improvements")
            lines.append("")
            lines.append("| Metric | Baseline | Current | Delta |")
            lines.append("|--------|----------|---------|-------|")
            for i in improvements:
                lines.append(
                    f"| {i['metric']} | {i['baseline']} | {i['current']} | {i['delta']:+.4f} |"
                )
            lines.append("")

    # Failure analysis
    fa = report.get("failure_analysis", {})
    has_any_failure = any(bool(v) for v in fa.values())
    if has_any_failure:
        lines.append("## Failure Analysis")
        lines.append("")
        if fa.get("retrieval_miss"):
            lines.append(f"- **Retrieval miss** (expected source not in top-5): {', '.join(fa['retrieval_miss'])}")
        if fa.get("wrong_no_answer_behavior"):
            lines.append(f"- **Wrong no-answer behavior**: {', '.join(fa['wrong_no_answer_behavior'])}")
        if fa.get("low_keyword_coverage"):
            lines.append(f"- **Low keyword coverage** (<50%): {', '.join(fa['low_keyword_coverage'])}")
        if fa.get("isolation_failures"):
            lines.append(f"- **Isolation failure** (forbidden source leaked): {', '.join(fa['isolation_failures'])}")
        if fa.get("fallback_responses"):
            lines.append(f"- **Fallback response** (LLM/API error): {', '.join(fa['fallback_responses'])}")
        lines.append("")

    # Per-example results
    lines.append("## Per-Example Results")
    lines.append("")
    lines.append("| ID | Category | Diff | Pass | Hit@5 | RR | KW Cov | No-Ans OK |")
    lines.append("|----|----------|------|------|-------|----|--------|-----------|")

    for r in report.get("per_example", []):
        pass_icon = "✅" if r.get("overall_pass") else "❌"
        lines.append(
            f"| {r.get('eval_id')} "
            f"| {r.get('category')} "
            f"| {r.get('difficulty')} "
            f"| {pass_icon} "
            f"| {'✓' if r.get('hit_5') else '✗'} "
            f"| {r.get('rr', 0):.2f} "
            f"| {r.get('keyword_coverage', 1.0):.2f} "
            f"| {'✓' if r.get('no_answer_correct', True) else '✗'} |"
        )
    lines.append("")
    lines.append("---")
    lines.append("*Generated by ClassroomRAG Evaluation Harness*")

    return "\n".join(lines)
