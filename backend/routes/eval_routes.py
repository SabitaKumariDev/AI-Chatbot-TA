"""
routes/eval_routes.py
---------------------
FastAPI router for the ClassroomRAG Evaluation Harness API.

Endpoints:
  POST /api/eval/seed         Seed fixture data (professor only)
  POST /api/eval/run          Run full evaluation
  GET  /api/eval/dataset      Retrieve the golden dataset
  GET  /api/eval/baselines    List saved baselines
  POST /api/eval/baselines/{name}   Save current report as a named baseline
  GET  /api/eval/baselines/{name}   Get a saved baseline
  POST /api/eval/compare      Compare a report against a baseline
"""
import asyncio
import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from pydantic import BaseModel

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/eval", tags=["evaluation"])

# Thread pool for blocking seed operations (runs sync pymongo + embedding)
_executor = ThreadPoolExecutor(max_workers=1)


# ─── Request / Response models ────────────────────────────────────────────────

class EvalRunRequest(BaseModel):
    k: int = 5
    retrieval_only: bool = False
    use_llm_judge: bool = False
    eval_ids: Optional[List[str]] = None
    baseline: Optional[str] = None


class BaselineSaveRequest(BaseModel):
    report: dict


class BaselineCompareRequest(BaseModel):
    current_report: dict
    baseline_name: str


# ─── Lazy runner accessor ─────────────────────────────────────────────────────

_runner_cache = None


def _get_runner():
    """Return a cached EvalRunner (initialized from env on first call)."""
    global _runner_cache
    if _runner_cache is None:
        from eval.runner import create_runner_from_env
        _runner_cache = create_runner_from_env()
    return _runner_cache


# ─── Endpoints ────────────────────────────────────────────────────────────────

@router.post("/seed")
async def seed_eval_data(
    email: str = "professor@classroom.edu",
):
    """
    Seed fixture course materials for evaluation.

    Creates an eval workspace, ML course, and History course, then ingests
    the fixture .txt files directly (bypasses Celery).  Idempotent.
    """
    from eval.seed_eval_data import seed

    loop = asyncio.get_event_loop()
    try:
        result = await loop.run_in_executor(_executor, lambda: seed(instructor_email=email))
        return {"status": "ok", "seeded": result}
    except Exception as exc:
        logger.error("eval seed error: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc))


@router.get("/dataset")
async def get_eval_dataset():
    """Return the golden evaluation dataset (JSON)."""
    from eval.dataset import EvalDataset
    try:
        dataset = EvalDataset.load()
        return {
            "version": dataset.version,
            "description": dataset.description,
            "n_examples": len(dataset.examples),
            "category_counts": dataset.category_counts,
            "examples": [e.model_dump() for e in dataset.examples],
        }
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/run")
async def run_evaluation(request: EvalRunRequest):
    """
    Run evaluation against the real RAG pipeline.

    Returns the full report including per-example results, summary metrics,
    and optional regression comparison.
    """
    from eval.dataset import EvalDataset, load_manifest
    from eval.reporter import save_json_report, save_markdown_report
    from eval.regression import compare_against_baseline

    try:
        dataset = EvalDataset.load()
        manifest = load_manifest()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    if not manifest:
        raise HTTPException(
            status_code=422,
            detail="Eval manifest not found. Run POST /api/eval/seed first.",
        )

    runner = _get_runner()
    if request.retrieval_only:
        runner.generator = None

    report = await runner.run_dataset(
        dataset=dataset,
        manifest=manifest,
        k=request.k,
        retrieval_only=request.retrieval_only,
        use_llm_judge=request.use_llm_judge,
        eval_ids=request.eval_ids,
    )

    # Optional baseline comparison
    if request.baseline:
        try:
            comparison = compare_against_baseline(
                current_report=report,
                baseline_name_or_path=request.baseline,
            )
            report["regression"] = comparison
        except FileNotFoundError:
            report["regression"] = {
                "error": f"Baseline '{request.baseline}' not found."
            }

    # Save reports to disk
    reports_dir = str(Path(__file__).parent.parent / "eval" / "reports")
    run_id = report["run_id"]
    save_json_report(report, reports_dir, run_id)
    save_markdown_report(report, reports_dir, run_id)

    return report


@router.get("/baselines")
async def list_baselines():
    """List all saved evaluation baselines."""
    from eval.regression import list_baselines as _list
    return {"baselines": _list()}


@router.get("/baselines/{name}")
async def get_baseline(name: str):
    """Retrieve a saved baseline by name."""
    from eval.regression import load_baseline
    try:
        return load_baseline(name)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/baselines/{name}")
async def save_baseline(name: str, request: BaselineSaveRequest):
    """Save a report as a named baseline."""
    from eval.regression import save_baseline as _save
    try:
        path = _save(request.report, name)
        return {"status": "saved", "name": name, "path": str(path)}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/compare")
async def compare_baseline(request: BaselineCompareRequest):
    """Compare a report against a saved baseline and return regression analysis."""
    from eval.regression import compare_against_baseline
    try:
        return compare_against_baseline(
            current_report=request.current_report,
            baseline_name_or_path=request.baseline_name,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
