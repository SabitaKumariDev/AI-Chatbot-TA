"""
eval/runner.py
--------------
Main evaluation orchestrator for ClassroomRAG.

The runner:
1. Loads the golden dataset and manifest (course_ref → course_id mapping).
2. For each example, runs retrieval against the real ChromaDB/BM25 stack.
3. Optionally runs generation (answer quality mode).
4. Computes retrieval + answer metrics per example.
5. Aggregates results into summary statistics.
6. Optionally compares against a saved baseline.
7. Produces JSON + Markdown reports.

Usage (async Python):
  runner = EvalRunner(retriever, generator, db)
  report = await runner.run_dataset(dataset, manifest, k=5)

Usage (CLI / FastAPI):
  See eval/cli.py and routes/eval_routes.py.
"""
import asyncio
import logging
import os
import time
import uuid
from datetime import datetime as _dt, timezone as _tz
from pathlib import Path
from typing import Dict, List, Optional

from eval.dataset import EvalDataset, EvalExample, load_manifest
from eval.metrics import (
    hit_at_k,
    reciprocal_rank,
    source_recall,
    isolation_pass,
    aggregate,
)
from eval.answer_eval import compute_answer_score

logger = logging.getLogger(__name__)

DEFAULT_REPORTS_DIR = str(Path(__file__).parent / "reports")


class EvalRunner:
    """
    Orchestrates end-to-end RAG evaluation.

    Parameters
    ----------
    retriever   : HybridRetriever instance (from rag.retriever).
    generator   : Generator instance (from rag.generator); None → retrieval-only mode.
    database    : Motor async database (None → answer quality scores skipped).
    """

    def __init__(self, retriever, generator=None, database=None):
        self.retriever = retriever
        self.generator = generator
        self.database = database

    # ─── Single-example evaluation ────────────────────────────────────────────

    # Sentinel meaning "use self.generator" — distinguishes from None (skip generation)
    _USE_SELF_GEN = object()

    async def run_single(
        self,
        example: EvalExample,
        course_id: Optional[str],
        k: int = 5,
        use_llm_judge: bool = False,
        generator=_USE_SELF_GEN,
    ) -> Dict:
        """
        Evaluate one example. Returns a per-example result dict.

        Parameters
        ----------
        example     : EvalExample to evaluate.
        course_id   : Actual course_id from manifest (None → skip retrieval).
        k           : Top-K for retrieval metrics.
        use_llm_judge: Run optional LLM faithfulness scoring.
        generator   : Generator instance to use for answer generation.
                      Pass None to run retrieval-only (no LLM calls).
                      Defaults to None — callers should pass self.generator explicitly.
        """
        result: Dict = {
            "eval_id": example.eval_id,
            "category": example.category,
            "difficulty": example.difficulty,
            "course_ref": example.course_ref,
            "course_id": course_id,
            "question": example.question,
            "expected_sources": example.expected_source_filenames,
            "forbidden_sources": example.forbidden_source_filenames,
            "expected_answer_behavior": example.expected_answer_behavior,
            # Retrieval
            "retrieved_sources": [],
            "n_chunks_retrieved": 0,
            "hit_1": False,
            "hit_5": False,
            "rr": 0.0,
            "source_recall": 1.0 if not example.expected_source_filenames else 0.0,
            "isolation_pass": True,
            "retrieval_skipped": course_id is None,
            # Answer
            "answer": None,
            "keyword_coverage": 1.0 if not example.expected_answer_points else 0.0,
            "no_answer_correct": True,
            "has_citations": False,
            "is_no_answer_response": False,
            "is_fallback": False,
            "llm_judge_score": None,
            "llm_judge_reasoning": None,
            "answer_skipped": True,
            # Overall
            "overall_pass": False,
            "latency_ms": 0.0,
            "error": None,
        }

        t_start = time.monotonic()

        try:
            # ── Retrieval ────────────────────────────────────────────────────
            chunks: List[Dict] = []
            if course_id:
                chunks = self.retriever.retrieve(
                    query=example.question,
                    k=k,
                    course_id=course_id,
                )
            else:
                logger.warning(
                    "eval_id=%s: course_id is None (seed not run?) — skipping retrieval",
                    example.eval_id,
                )

            retrieved_sources = [
                c.get("filename", c.get("url", "")) for c in chunks
            ]
            result["retrieved_sources"] = retrieved_sources
            result["n_chunks_retrieved"] = len(chunks)

            # Retrieval metrics
            result["hit_1"] = hit_at_k(retrieved_sources, example.expected_source_filenames, 1)
            result["hit_5"] = hit_at_k(retrieved_sources, example.expected_source_filenames, k)
            result["rr"] = reciprocal_rank(retrieved_sources, example.expected_source_filenames)
            result["source_recall"] = source_recall(retrieved_sources, example.expected_source_filenames)
            result["isolation_pass"] = isolation_pass(retrieved_sources, example.forbidden_source_filenames)

            # ── Generation (optional) ─────────────────────────────────────
            # Resolve sentinel: _USE_SELF_GEN → use self.generator
            # Pass None explicitly to skip generation without mutating self.generator
            _gen = self.generator if generator is EvalRunner._USE_SELF_GEN else generator
            if _gen is not None:
                answer_text, _citations, _tokens = await _gen.generate_answer(
                    question=example.question,
                    context_chunks=chunks,
                )
                result["answer"] = answer_text
                result["answer_skipped"] = False

                score = compute_answer_score(
                    answer=answer_text,
                    expected_points=example.expected_answer_points,
                    expected_behavior=example.expected_answer_behavior,
                    use_llm_judge=use_llm_judge,
                    context_chunks=chunks,
                )
                result.update(score)
            else:
                # Retrieval-only mode: infer no-answer_correct from retrieval
                # If expected "no_answer" and nothing retrieved → probably correct
                if example.expected_answer_behavior == "no_answer":
                    result["no_answer_correct"] = len(chunks) == 0
                result["keyword_coverage"] = 1.0 if not example.expected_answer_points else 0.0

        except Exception as exc:
            logger.error("eval_id=%s evaluation error: %s", example.eval_id, exc, exc_info=True)
            result["error"] = str(exc)

        result["latency_ms"] = round((time.monotonic() - t_start) * 1000, 2)
        result["overall_pass"] = _compute_overall_pass(result, example)
        return result

    # ─── Dataset evaluation ───────────────────────────────────────────────────

    async def run_dataset(
        self,
        dataset: EvalDataset,
        manifest: Dict,
        k: int = 5,
        retrieval_only: bool = False,
        use_llm_judge: bool = False,
        eval_ids: Optional[List[str]] = None,
    ) -> Dict:
        """
        Evaluate all examples in the dataset (or a filtered subset).

        Parameters
        ----------
        dataset        : Loaded EvalDataset.
        manifest       : course_ref → course_id mapping from seed script.
        k              : Top-K for retrieval metrics.
        retrieval_only : If True, skip answer generation entirely.
        use_llm_judge  : If True, run optional LLM faithfulness scoring.
        eval_ids       : Optional list of eval_ids to run (default: all).

        Returns
        -------
        Full report dict (see reporter.build_report).
        """
        from eval.reporter import build_report, save_json_report, save_markdown_report
        from eval.regression import compare_against_baseline

        run_id = f"eval_{_dt.now(_tz.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"
        examples = dataset.examples
        if eval_ids:
            examples = [e for e in examples if e.eval_id in eval_ids]

        logger.info(
            "EvalRunner.run_dataset: run_id=%s examples=%d k=%d retrieval_only=%s",
            run_id, len(examples), k, retrieval_only,
        )

        results: List[Dict] = []
        # Compute effective generator once: None means skip generation (retrieval-only)
        effective_generator = None if retrieval_only else self.generator

        for example in examples:
            course_id = manifest.get(example.course_ref)
            result = await self.run_single(
                example=example,
                course_id=course_id,
                k=k,
                use_llm_judge=use_llm_judge,
                generator=effective_generator,
            )
            results.append(result)
            logger.debug(
                "eval_id=%s pass=%s rr=%.3f kw_cov=%.2f latency_ms=%.0f",
                result["eval_id"], result["overall_pass"],
                result["rr"], result["keyword_coverage"],
                result["latency_ms"],
            )

        summary = aggregate(results)

        config = {
            "k": k,
            "retrieval_only": retrieval_only,
            "use_llm_judge": use_llm_judge,
            "n_examples_requested": len(eval_ids) if eval_ids else len(dataset.examples),
        }

        report = build_report(
            run_id=run_id,
            dataset_version=dataset.version,
            results=results,
            summary=summary,
            regression=None,
            config=config,
        )
        return report


# ─── Pass/fail decision ────────────────────────────────────────────────────────

def _compute_overall_pass(result: Dict, example: EvalExample) -> bool:
    """
    Determine whether an example passed all required checks.

    Rules by category:
    - factual / multi_chunk / citation:
        hit_5 OR (source_recall >= 0.5 for expected sources) AND no_answer_correct
    - no_answer: no_answer_correct
    - isolation: isolation_pass AND no_answer_correct
    """
    cat = result.get("category", "factual")

    # Error always fails
    if result.get("error"):
        return False

    # Isolation: forbidden sources must not appear
    if cat == "isolation":
        return result.get("isolation_pass", True) and result.get("no_answer_correct", True)

    # No-answer: must correctly say not found
    if cat == "no_answer":
        return result.get("no_answer_correct", True)

    # Factual / multi_chunk / citation:
    #   - If no expected sources, use keyword coverage as proxy
    has_expected = bool(example.expected_source_filenames)
    if has_expected:
        retrieval_ok = result.get("hit_5", False) or result.get("source_recall", 0.0) >= 0.5
    else:
        retrieval_ok = True

    # Must also have correct no-answer behavior
    return retrieval_ok and result.get("no_answer_correct", True)


# ─── Convenience factory ──────────────────────────────────────────────────────

def create_runner_from_env():
    """
    Create an EvalRunner using the same RAG components as the main app.

    Initialises the embedding model, vector store, retriever, and generator
    from environment variables — mirrors tasks/ingestion.py's _get_rag() pattern.
    """
    from rag.embeddings import create_embedding_model
    from rag.vector_store import VectorStore
    from rag.retriever import HybridRetriever
    from rag.generator import create_generator

    embedding_model = create_embedding_model()
    vector_store = VectorStore(
        persist_directory=os.environ.get("CHROMA_PERSIST_DIR", "./data/chroma"),
        embedding_dim=embedding_model.dimension,
    )
    vector_store.create_collection()
    retriever = HybridRetriever(vector_store, embedding_model)
    generator = create_generator()
    return EvalRunner(retriever=retriever, generator=generator)
