"""
eval/regression.py
------------------
Baseline storage and regression comparison for ClassroomRAG evaluations.

Usage:
  # Save a report as a named baseline
  save_baseline(report, "v1")

  # Compare a current report against the baseline
  result = compare_against_baseline(current_report, "v1")

  # List all saved baselines
  names = list_baselines()

Thresholds:
  Defaults are conservative (5-10% drops trigger a regression flag).
  Override by passing a custom thresholds dict to compare_against_baseline().
"""
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

BASELINES_DIR = Path(__file__).parent / "baselines"

DEFAULT_THRESHOLDS: Dict[str, float] = {
    "mrr":                    0.05,   # MRR drop > 5 % → regression
    "hit_1":                  0.05,   # Hit@1 drop > 5 %
    "hit_5":                  0.05,   # Hit@5 drop > 5 %
    "source_recall":          0.05,
    "keyword_coverage":       0.05,
    "no_answer_accuracy":     0.10,   # no-answer handling can vary more
    "overall_pass_rate":      0.05,
    "isolation_pass_rate":    0.02,   # very sensitive — isolation must be near-perfect
}


# ─── Baseline persistence ─────────────────────────────────────────────────────

def _baseline_path(name: str) -> Path:
    BASELINES_DIR.mkdir(parents=True, exist_ok=True)
    return BASELINES_DIR / f"{name}.json"


def save_baseline(report: dict, name: str) -> Path:
    """
    Save a full evaluation report as a named baseline.

    Parameters
    ----------
    report : Full evaluation report dict (output of runner.run_dataset()).
    name   : Baseline name, e.g. "v1" or "pre-refactor".

    Returns
    -------
    Path to the saved file.
    """
    path = _baseline_path(name)
    payload = {
        "name": name,
        "saved_at": datetime.now(timezone.utc).isoformat(),
        "report": report,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    logger.info("Saved baseline '%s' to %s", name, path)
    return path


def load_baseline(name: str) -> dict:
    """
    Load a saved baseline by name.

    Raises FileNotFoundError if the baseline doesn't exist.
    """
    path = _baseline_path(name)
    if not path.exists():
        raise FileNotFoundError(
            f"Baseline '{name}' not found at {path}. "
            f"Available: {list_baselines()}"
        )
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_baseline_from_path(path: str) -> dict:
    """Load a baseline from an arbitrary file path."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Baseline file not found: {path}")
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def list_baselines() -> List[str]:
    """Return names of all saved baselines (without .json extension)."""
    BASELINES_DIR.mkdir(parents=True, exist_ok=True)
    return [p.stem for p in sorted(BASELINES_DIR.glob("*.json"))]


# ─── Regression comparison ────────────────────────────────────────────────────

def compare_against_baseline(
    current_report: dict,
    baseline_name_or_path: str,
    thresholds: Optional[Dict[str, float]] = None,
    from_path: bool = False,
) -> dict:
    """
    Compare the current evaluation report against a saved baseline.

    Parameters
    ----------
    current_report          : Full evaluation report from runner.run_dataset().
    baseline_name_or_path   : Baseline name (if from_path=False) or file path.
    thresholds              : Override default regression thresholds.
    from_path               : If True, treat baseline_name_or_path as a file path.

    Returns
    -------
    dict with keys:
      has_regression    bool   True if any metric dropped beyond threshold.
      regressions       list   List of regression detail dicts.
      improvements      list   List of metric improvement dicts.
      summary           str    One-line human-readable summary.
      baseline_info     dict   Name, saved_at of the loaded baseline.
      metric_deltas     dict   Per-metric delta values.
    """
    if thresholds is None:
        thresholds = DEFAULT_THRESHOLDS

    if from_path:
        baseline_payload = load_baseline_from_path(baseline_name_or_path)
    else:
        baseline_payload = load_baseline(baseline_name_or_path)

    baseline_report = baseline_payload.get("report", baseline_payload)
    current_summary = current_report.get("summary", {})
    baseline_summary = baseline_report.get("summary", {})

    regressions: List[dict] = []
    improvements: List[dict] = []
    metric_deltas: Dict[str, float] = {}

    tracked_metrics = [
        "mrr", "hit_1", "hit_5", "source_recall",
        "keyword_coverage", "no_answer_accuracy", "overall_pass_rate",
        "isolation_pass_rate",
    ]

    for metric in tracked_metrics:
        current_val = current_summary.get(metric)
        baseline_val = baseline_summary.get(metric)

        if current_val is None or baseline_val is None:
            continue

        delta = round(float(current_val) - float(baseline_val), 4)
        metric_deltas[metric] = delta
        threshold = thresholds.get(metric, 0.05)

        if delta < -threshold:
            regressions.append({
                "metric": metric,
                "baseline": round(float(baseline_val), 4),
                "current": round(float(current_val), 4),
                "delta": delta,
                "threshold": -threshold,
                "severity": "high" if abs(delta) > threshold * 2 else "medium",
            })
        elif delta > threshold:
            improvements.append({
                "metric": metric,
                "baseline": round(float(baseline_val), 4),
                "current": round(float(current_val), 4),
                "delta": delta,
            })

    has_regression = len(regressions) > 0

    if has_regression:
        reg_names = ", ".join(r["metric"] for r in regressions)
        summary = f"REGRESSION DETECTED: {len(regressions)} metric(s) dropped beyond threshold ({reg_names})."
    elif improvements:
        imp_names = ", ".join(i["metric"] for i in improvements)
        summary = f"No regression. {len(improvements)} metric(s) improved ({imp_names})."
    else:
        summary = "No regression. Metrics are stable vs baseline."

    return {
        "has_regression": has_regression,
        "regressions": regressions,
        "improvements": improvements,
        "summary": summary,
        "baseline_info": {
            "name": baseline_payload.get("name", baseline_name_or_path),
            "saved_at": baseline_payload.get("saved_at", "unknown"),
        },
        "metric_deltas": metric_deltas,
    }
