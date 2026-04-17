"""
tests/test_eval.py
------------------
Test suite for the P3 Evaluation Harness.

Test categories:
1. Dataset schema validation
2. Retrieval metric calculations (Hit@K, MRR, source recall, isolation)
3. Answer evaluation (keyword coverage, no-answer detection, citations)
4. Regression comparison logic
5. Report generation (JSON structure + Markdown rendering)
6. Runner integration (with mocked retriever/generator)
7. No-answer edge cases
"""
import asyncio
import json
import sys
from pathlib import Path
from typing import List, Optional
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# Ensure backend root is importable
ROOT_DIR = Path(__file__).parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from eval.dataset import EvalDataset, EvalExample, load_manifest, DATASET_PATH
from eval.metrics import (
    hit_at_k,
    reciprocal_rank,
    source_recall,
    isolation_pass,
    mean_reciprocal_rank,
    aggregate,
)
from eval.answer_eval import (
    keyword_coverage,
    is_no_answer_response,
    has_citations,
    no_answer_correct,
    compute_answer_score,
)
from eval.regression import (
    compare_against_baseline,
    save_baseline,
    load_baseline,
    list_baselines,
    DEFAULT_THRESHOLDS,
)
from eval.reporter import build_report, _render_markdown, _analyze_failures


# ─────────────────────────────────────────────────────────────────────────────
# 1. Dataset schema validation
# ─────────────────────────────────────────────────────────────────────────────

class TestDatasetSchema:
    def test_load_golden_dataset(self):
        """Golden dataset should load and validate without errors."""
        dataset = EvalDataset.load()
        assert len(dataset.examples) >= 10, "Should have at least 10 examples"
        assert dataset.version == "1.0"

    def test_dataset_has_required_categories(self):
        dataset = EvalDataset.load()
        cats = {e.category for e in dataset.examples}
        assert "factual" in cats
        assert "no_answer" in cats
        assert "isolation" in cats

    def test_all_examples_have_unique_eval_ids(self):
        dataset = EvalDataset.load()
        ids = [e.eval_id for e in dataset.examples]
        assert len(ids) == len(set(ids)), "All eval_ids must be unique"

    def test_no_empty_questions(self):
        dataset = EvalDataset.load()
        for ex in dataset.examples:
            assert ex.question.strip(), f"{ex.eval_id}: question must not be empty"

    def test_isolation_examples_have_forbidden_sources(self):
        dataset = EvalDataset.load()
        for ex in dataset.examples:
            if ex.category == "isolation":
                assert ex.forbidden_source_filenames, (
                    f"{ex.eval_id}: isolation examples must have forbidden_source_filenames"
                )

    def test_isolation_examples_expect_no_answer(self):
        dataset = EvalDataset.load()
        for ex in dataset.examples:
            if ex.category == "isolation":
                assert ex.expected_answer_behavior == "no_answer", (
                    f"{ex.eval_id}: isolation examples should expect no_answer behavior"
                )

    def test_no_answer_examples_have_no_expected_sources(self):
        dataset = EvalDataset.load()
        for ex in dataset.examples:
            if ex.category == "no_answer":
                assert ex.expected_source_filenames == [], (
                    f"{ex.eval_id}: no_answer examples should not have expected sources"
                )

    def test_by_category_filtering(self):
        dataset = EvalDataset.load()
        factual = dataset.by_category("factual")
        assert all(e.category == "factual" for e in factual)

    def test_category_counts_non_zero(self):
        dataset = EvalDataset.load()
        counts = dataset.category_counts
        assert counts.get("factual", 0) >= 2
        assert counts.get("no_answer", 0) >= 2

    def test_example_pydantic_validation_rejects_empty_eval_id(self):
        with pytest.raises(Exception):
            EvalExample(
                eval_id="",
                category="factual",
                difficulty="easy",
                course_ref="ref",
                question="Q?",
            )

    def test_example_pydantic_validation_rejects_empty_question(self):
        with pytest.raises(Exception):
            EvalExample(
                eval_id="E999",
                category="factual",
                difficulty="easy",
                course_ref="ref",
                question="  ",
            )


# ─────────────────────────────────────────────────────────────────────────────
# 2. Retrieval metrics
# ─────────────────────────────────────────────────────────────────────────────

class TestHitAtK:
    def test_hit_when_expected_in_top_k(self):
        assert hit_at_k(["a.txt", "b.txt", "c.txt"], ["b.txt"], k=3) is True

    def test_miss_when_expected_beyond_k(self):
        assert hit_at_k(["a.txt", "b.txt", "c.txt"], ["d.txt"], k=3) is False

    def test_hit_at_1_first_result(self):
        assert hit_at_k(["a.txt", "b.txt"], ["a.txt"], k=1) is True

    def test_miss_at_1_second_result(self):
        assert hit_at_k(["a.txt", "b.txt"], ["b.txt"], k=1) is False

    def test_empty_expected_sources_is_true(self):
        """No expected sources → trivially True (not a retrieval failure)."""
        assert hit_at_k(["a.txt"], [], k=5) is True

    def test_empty_retrieved_with_expected_is_false(self):
        assert hit_at_k([], ["a.txt"], k=5) is False

    def test_k_larger_than_retrieved(self):
        assert hit_at_k(["a.txt"], ["a.txt"], k=100) is True

    def test_multiple_expected_any_match(self):
        assert hit_at_k(["a.txt", "c.txt"], ["b.txt", "c.txt"], k=5) is True


class TestReciprocalRank:
    def test_first_rank_returns_1(self):
        assert reciprocal_rank(["a.txt"], ["a.txt"]) == 1.0

    def test_second_rank_returns_half(self):
        rr = reciprocal_rank(["x.txt", "a.txt"], ["a.txt"])
        assert abs(rr - 0.5) < 0.001

    def test_not_found_returns_zero(self):
        assert reciprocal_rank(["x.txt", "y.txt"], ["a.txt"]) == 0.0

    def test_empty_expected_returns_one(self):
        assert reciprocal_rank(["x.txt"], []) == 1.0

    def test_empty_retrieved_returns_zero(self):
        assert reciprocal_rank([], ["a.txt"]) == 0.0

    def test_multiple_expected_first_match(self):
        # ["a", "b", "c"] — b is expected, first at rank 2
        rr = reciprocal_rank(["a.txt", "b.txt", "c.txt"], ["b.txt", "d.txt"])
        assert abs(rr - 0.5) < 0.001


class TestSourceRecall:
    def test_all_found(self):
        assert source_recall(["a.txt", "b.txt"], ["a.txt", "b.txt"]) == 1.0

    def test_none_found(self):
        assert source_recall(["x.txt"], ["a.txt"]) == 0.0

    def test_partial(self):
        r = source_recall(["a.txt", "x.txt"], ["a.txt", "b.txt"])
        assert abs(r - 0.5) < 0.001

    def test_empty_expected_is_perfect(self):
        assert source_recall(["x.txt"], []) == 1.0

    def test_empty_retrieved_with_expected_is_zero(self):
        assert source_recall([], ["a.txt"]) == 0.0


class TestIsolationPass:
    def test_no_forbidden_passes(self):
        assert isolation_pass(["any.txt"], []) is True

    def test_forbidden_not_present_passes(self):
        assert isolation_pass(["history.txt"], ["ml.txt"]) is True

    def test_forbidden_present_fails(self):
        assert isolation_pass(["ml.txt", "other.txt"], ["ml.txt"]) is False

    def test_empty_retrieved_with_forbidden_passes(self):
        assert isolation_pass([], ["ml.txt"]) is True


class TestMRR:
    def test_mrr_perfect(self):
        assert mean_reciprocal_rank([1.0, 1.0, 1.0]) == 1.0

    def test_mrr_zero(self):
        assert mean_reciprocal_rank([0.0, 0.0]) == 0.0

    def test_mrr_average(self):
        mrr = mean_reciprocal_rank([1.0, 0.5])
        assert abs(mrr - 0.75) < 0.001

    def test_mrr_empty_list(self):
        assert mean_reciprocal_rank([]) == 0.0


class TestAggregate:
    def _make_results(self, count=3):
        return [
            {
                "eval_id": f"E{i:03d}",
                "category": "factual",
                "difficulty": "easy",
                "hit_1": True,
                "hit_5": True,
                "rr": 1.0,
                "source_recall": 1.0,
                "isolation_pass": True,
                "keyword_coverage": 0.8,
                "no_answer_correct": True,
                "has_citations": True,
                "overall_pass": True,
                "expected_sources": ["doc.txt"],
                "expected_answer_behavior": "answer",
            }
            for i in range(count)
        ]

    def test_aggregate_perfect_results(self):
        summary = aggregate(self._make_results())
        assert summary["mrr"] == 1.0
        assert summary["hit_5"] == 1.0
        assert summary["overall_pass_rate"] == 1.0

    def test_aggregate_n_examples(self):
        assert aggregate(self._make_results(5))["n_examples"] == 5

    def test_aggregate_empty_returns_empty(self):
        assert aggregate([]) == {}

    def test_aggregate_by_category_present(self):
        summary = aggregate(self._make_results())
        assert "by_category" in summary
        assert "factual" in summary["by_category"]


# ─────────────────────────────────────────────────────────────────────────────
# 3. Answer evaluation
# ─────────────────────────────────────────────────────────────────────────────

class TestKeywordCoverage:
    def test_all_points_present(self):
        ans = "gradient descent minimizes the loss function by updating parameters"
        points = ["gradient", "loss", "parameters"]
        assert keyword_coverage(ans, points) == 1.0

    def test_none_present(self):
        ans = "The capital of France is Paris."
        points = ["gradient", "optimization", "neural"]
        assert keyword_coverage(ans, points) == 0.0

    def test_partial(self):
        ans = "gradient descent is an optimization algorithm"
        points = ["gradient", "optimization", "loss", "backprop"]
        cov = keyword_coverage(ans, points)
        assert abs(cov - 0.5) < 0.01

    def test_case_insensitive(self):
        ans = "ReLU is an Activation function"
        assert keyword_coverage(ans, ["relu", "activation"]) == 1.0

    def test_empty_points_is_perfect(self):
        assert keyword_coverage("any answer", []) == 1.0


class TestNoAnswerDetection:
    def test_recognizes_standard_not_found(self):
        assert is_no_answer_response("I could not find this information in the uploaded course materials.")

    def test_recognizes_no_relevant_materials(self):
        assert is_no_answer_response("No relevant materials were found to answer this question.")

    def test_does_not_flag_real_answer(self):
        assert not is_no_answer_response("Gradient descent minimizes the loss by updating weights.")

    def test_case_insensitive_detection(self):
        assert is_no_answer_response("COULD NOT FIND this in the materials")


class TestCitationDetection:
    def test_detects_citation_markers(self):
        assert has_citations("According to [1], gradient descent is used.")

    def test_detects_multiple_citations(self):
        assert has_citations("As shown in [1] and [2], this approach...")

    def test_no_citation_markers(self):
        assert not has_citations("Gradient descent is an optimization algorithm.")

    def test_non_citation_brackets(self):
        # [abc] should NOT match — only [N] (digit)
        assert not has_citations("The formula [abc] is incorrect.")


class TestNoAnswerCorrect:
    def test_no_answer_expected_and_given(self):
        assert no_answer_correct("I could not find this in the materials.", "no_answer")

    def test_no_answer_expected_but_real_answer_given(self):
        assert not no_answer_correct("Gradient descent minimizes loss.", "no_answer")

    def test_answer_expected_and_given(self):
        assert no_answer_correct("Gradient descent minimizes loss.", "answer")

    def test_answer_expected_but_not_found_given(self):
        assert not no_answer_correct("Could not find this in materials.", "answer")


class TestComputeAnswerScore:
    def test_full_answer_scoring(self):
        ans = "Gradient descent is an optimization algorithm that minimizes the loss function."
        score = compute_answer_score(
            answer=ans,
            expected_points=["optimization", "loss"],
            expected_behavior="answer",
        )
        assert score["keyword_coverage"] == 1.0
        assert score["no_answer_correct"] is True
        assert score["is_no_answer_response"] is False
        assert score["is_fallback"] is False

    def test_no_answer_scoring(self):
        ans = "I could not find this information in the uploaded course materials."
        score = compute_answer_score(
            answer=ans,
            expected_points=[],
            expected_behavior="no_answer",
        )
        assert score["no_answer_correct"] is True
        assert score["is_no_answer_response"] is True


# ─────────────────────────────────────────────────────────────────────────────
# 4. Regression comparison
# ─────────────────────────────────────────────────────────────────────────────

class TestRegressionComparison:
    def _make_report(self, mrr=0.8, hit_5=0.9, keyword_coverage=0.7, overall_pass_rate=0.8):
        return {
            "run_id": "test_run",
            "summary": {
                "mrr": mrr,
                "hit_1": 0.6,
                "hit_5": hit_5,
                "source_recall": 0.85,
                "keyword_coverage": keyword_coverage,
                "no_answer_accuracy": 1.0,
                "isolation_pass_rate": 1.0,
                "overall_pass_rate": overall_pass_rate,
            },
        }

    def test_no_regression_stable_metrics(self, tmp_path):
        baseline_report = self._make_report()
        current_report = self._make_report()  # identical

        import eval.regression as reg_mod
        original_dir = reg_mod.BASELINES_DIR
        reg_mod.BASELINES_DIR = tmp_path

        try:
            save_baseline(baseline_report, "test_v1")
            result = compare_against_baseline(current_report, "test_v1")
            assert not result["has_regression"]
        finally:
            reg_mod.BASELINES_DIR = original_dir

    def test_regression_detected_on_mrr_drop(self, tmp_path):
        baseline = self._make_report(mrr=0.8)
        current = self._make_report(mrr=0.6)  # drop of 0.2 > threshold 0.05

        import eval.regression as reg_mod
        original_dir = reg_mod.BASELINES_DIR
        reg_mod.BASELINES_DIR = tmp_path

        try:
            save_baseline(baseline, "test_v2")
            result = compare_against_baseline(current, "test_v2")
            assert result["has_regression"]
            metrics = [r["metric"] for r in result["regressions"]]
            assert "mrr" in metrics
        finally:
            reg_mod.BASELINES_DIR = original_dir

    def test_improvement_detected(self, tmp_path):
        baseline = self._make_report(hit_5=0.5)
        current = self._make_report(hit_5=0.9)  # big improvement

        import eval.regression as reg_mod
        original_dir = reg_mod.BASELINES_DIR
        reg_mod.BASELINES_DIR = tmp_path

        try:
            save_baseline(baseline, "test_v3")
            result = compare_against_baseline(current, "test_v3")
            assert not result["has_regression"]
            metrics = [i["metric"] for i in result["improvements"]]
            assert "hit_5" in metrics
        finally:
            reg_mod.BASELINES_DIR = original_dir

    def test_list_baselines(self, tmp_path):
        import eval.regression as reg_mod
        original_dir = reg_mod.BASELINES_DIR
        reg_mod.BASELINES_DIR = tmp_path

        try:
            report = self._make_report()
            save_baseline(report, "v_list_test")
            names = list_baselines()
            assert "v_list_test" in names
        finally:
            reg_mod.BASELINES_DIR = original_dir

    def test_load_nonexistent_baseline_raises(self):
        with pytest.raises(FileNotFoundError):
            load_baseline("__nonexistent_baseline__")

    def test_regression_summary_text_contains_metrics(self, tmp_path):
        baseline = self._make_report(mrr=0.9, hit_5=0.9)
        current = self._make_report(mrr=0.5, hit_5=0.5)

        import eval.regression as reg_mod
        original_dir = reg_mod.BASELINES_DIR
        reg_mod.BASELINES_DIR = tmp_path

        try:
            save_baseline(baseline, "test_v4")
            result = compare_against_baseline(current, "test_v4")
            assert "REGRESSION" in result["summary"]
        finally:
            reg_mod.BASELINES_DIR = original_dir


# ─────────────────────────────────────────────────────────────────────────────
# 5. Report generation
# ─────────────────────────────────────────────────────────────────────────────

class TestReporter:
    def _make_result(self, eval_id="E001", category="factual", overall_pass=True,
                     hit_5=True, rr=1.0, keyword_coverage=1.0, no_answer_correct=True):
        return {
            "eval_id": eval_id,
            "category": category,
            "difficulty": "easy",
            "overall_pass": overall_pass,
            "hit_1": True,
            "hit_5": hit_5,
            "rr": rr,
            "source_recall": 1.0,
            "isolation_pass": True,
            "keyword_coverage": keyword_coverage,
            "no_answer_correct": no_answer_correct,
            "has_citations": False,
            "is_fallback": False,
            "expected_sources": ["doc.txt"],
            "expected_answer_behavior": "answer",
        }

    def test_build_report_has_required_keys(self):
        report = build_report(
            run_id="test_run",
            dataset_version="1.0",
            results=[self._make_result()],
            summary={"mrr": 1.0, "hit_5": 1.0, "overall_pass_rate": 1.0, "n_examples": 1},
        )
        assert "run_id" in report
        assert "timestamp" in report
        assert "summary" in report
        assert "per_example" in report
        assert "failure_analysis" in report

    def test_failure_analysis_identifies_retrieval_miss(self):
        result = self._make_result(hit_5=False, overall_pass=False)
        fa = _analyze_failures([result])
        assert "E001" in fa["retrieval_miss"]

    def test_failure_analysis_identifies_wrong_no_answer(self):
        result = self._make_result(no_answer_correct=False, overall_pass=False)
        fa = _analyze_failures([result])
        assert "E001" in fa["wrong_no_answer_behavior"]

    def test_markdown_contains_summary_table(self):
        report = build_report(
            run_id="md_test",
            dataset_version="1.0",
            results=[self._make_result()],
            summary={"mrr": 0.8, "hit_5": 0.9, "hit_1": 0.7, "overall_pass_rate": 0.9,
                     "keyword_coverage": 0.85, "no_answer_accuracy": 1.0,
                     "isolation_pass_rate": 1.0, "source_recall": 0.9, "n_examples": 1},
        )
        md = _render_markdown(report)
        assert "## Summary Metrics" in md
        assert "MRR" in md
        assert "## Per-Example Results" in md

    def test_json_report_is_serializable(self, tmp_path):
        from eval.reporter import save_json_report
        report = build_report(
            run_id="json_test",
            dataset_version="1.0",
            results=[self._make_result()],
            summary={"mrr": 1.0, "n_examples": 1},
        )
        path = save_json_report(report, str(tmp_path), "json_test")
        assert path.exists()
        with open(path) as f:
            loaded = json.load(f)
        assert loaded["run_id"] == "json_test"

    def test_markdown_report_written(self, tmp_path):
        from eval.reporter import save_markdown_report
        report = build_report(
            run_id="md_write_test",
            dataset_version="1.0",
            results=[self._make_result()],
            summary={"mrr": 1.0, "n_examples": 1},
        )
        path = save_markdown_report(report, str(tmp_path), "md_write_test")
        assert path.exists()
        content = path.read_text()
        assert "ClassroomRAG Evaluation Report" in content

    def test_regression_section_in_markdown(self):
        report = build_report(
            run_id="reg_md_test",
            dataset_version="1.0",
            results=[self._make_result()],
            summary={"mrr": 0.8, "n_examples": 1},
            regression={
                "has_regression": True,
                "summary": "REGRESSION DETECTED: mrr dropped.",
                "regressions": [{"metric": "mrr", "baseline": 0.9, "current": 0.7,
                                  "delta": -0.2, "threshold": -0.05, "severity": "high"}],
                "improvements": [],
                "baseline_info": {"name": "v1", "saved_at": "2026-01-01T00:00:00"},
            },
        )
        md = _render_markdown(report)
        assert "Regression Summary" in md
        assert "REGRESSION DETECTED" in md


# ─────────────────────────────────────────────────────────────────────────────
# 6. Runner (mocked retriever and generator)
# ─────────────────────────────────────────────────────────────────────────────

class TestEvalRunner:
    def _make_example(self, eval_id="E001", category="factual", expected_behavior="answer"):
        return EvalExample(
            eval_id=eval_id,
            category=category,
            difficulty="easy",
            course_ref="eval_ml_fundamentals",
            question="What is gradient descent?",
            expected_source_filenames=["ml_fundamentals.txt"],
            forbidden_source_filenames=[],
            expected_answer_points=["optimization", "loss"],
            expected_answer_behavior=expected_behavior,
        )

    def _make_chunks(self):
        return [
            {"id": "c1", "text": "gradient descent is an optimization algorithm to minimize loss", "filename": "ml_fundamentals.txt", "score": 0.9},
        ]

    def test_run_single_retrieval_hit(self):
        from eval.runner import EvalRunner

        mock_retriever = MagicMock()
        mock_retriever.retrieve.return_value = self._make_chunks()

        runner = EvalRunner(retriever=mock_retriever, generator=None)
        example = self._make_example()

        result = asyncio.run(runner.run_single(example, course_id="course123", k=5))

        assert result["eval_id"] == "E001"
        assert result["hit_5"] is True
        assert result["rr"] > 0

    def test_run_single_retrieval_miss(self):
        from eval.runner import EvalRunner

        mock_retriever = MagicMock()
        mock_retriever.retrieve.return_value = []  # nothing retrieved

        runner = EvalRunner(retriever=mock_retriever, generator=None)
        example = self._make_example()

        result = asyncio.run(runner.run_single(example, course_id="course123", k=5))

        assert result["hit_5"] is False
        assert result["rr"] == 0.0

    def test_run_single_no_course_id_skips_retrieval(self):
        from eval.runner import EvalRunner

        mock_retriever = MagicMock()
        runner = EvalRunner(retriever=mock_retriever, generator=None)
        example = self._make_example()

        result = asyncio.run(runner.run_single(example, course_id=None, k=5))

        assert result["retrieval_skipped"] is True
        mock_retriever.retrieve.assert_not_called()

    def test_run_single_with_generator(self):
        from eval.runner import EvalRunner

        mock_retriever = MagicMock()
        mock_retriever.retrieve.return_value = self._make_chunks()

        mock_generator = AsyncMock()
        mock_generator.generate_answer = AsyncMock(
            return_value=("Gradient descent optimizes the loss function by updating parameters.", [], 0)
        )

        runner = EvalRunner(retriever=mock_retriever, generator=mock_generator)
        example = self._make_example()

        result = asyncio.run(runner.run_single(example, course_id="course123", k=5))

        assert result["answer"] is not None
        assert result["answer_skipped"] is False
        assert result["keyword_coverage"] > 0

    def test_run_single_isolation_pass(self):
        from eval.runner import EvalRunner

        mock_retriever = MagicMock()
        # Returns history chunks, not ML chunks
        mock_retriever.retrieve.return_value = [
            {"id": "h1", "text": "Charles Babbage invented the analytical engine.", "filename": "history_of_computing.txt", "score": 0.85},
        ]

        runner = EvalRunner(retriever=mock_retriever, generator=None)
        example = EvalExample(
            eval_id="E010",
            category="isolation",
            difficulty="hard",
            course_ref="eval_history_course",
            question="What is gradient descent?",
            expected_source_filenames=[],
            forbidden_source_filenames=["ml_fundamentals.txt", "neural_networks.txt"],
            expected_answer_points=[],
            expected_answer_behavior="no_answer",
        )

        result = asyncio.run(runner.run_single(example, course_id="history_course_id", k=5))

        assert result["isolation_pass"] is True

    def test_run_single_isolation_fail(self):
        from eval.runner import EvalRunner

        mock_retriever = MagicMock()
        # Returns ML chunks from forbidden source!
        mock_retriever.retrieve.return_value = [
            {"id": "m1", "text": "gradient descent minimizes loss", "filename": "ml_fundamentals.txt", "score": 0.9},
        ]

        runner = EvalRunner(retriever=mock_retriever, generator=None)
        example = EvalExample(
            eval_id="E010",
            category="isolation",
            difficulty="hard",
            course_ref="eval_history_course",
            question="What is gradient descent?",
            expected_source_filenames=[],
            forbidden_source_filenames=["ml_fundamentals.txt"],
            expected_answer_points=[],
            expected_answer_behavior="no_answer",
        )

        result = asyncio.run(runner.run_single(example, course_id="history_course_id", k=5))

        assert result["isolation_pass"] is False
        assert result["overall_pass"] is False


# ─────────────────────────────────────────────────────────────────────────────
# 7. No-answer edge cases
# ─────────────────────────────────────────────────────────────────────────────

class TestNoAnswerEdgeCases:
    def test_empty_context_triggers_no_answer_generator_response(self):
        """When no chunks are retrieved, generator returns no-materials message."""
        from eval.answer_eval import is_no_answer_response

        no_materials_msg = (
            "No relevant materials were found to answer this question. "
            "If you recently uploaded course materials, they may still be processing."
        )
        assert is_no_answer_response(no_materials_msg)

    def test_fallback_message_detected(self):
        from eval.answer_eval import is_fallback_response

        fallback = "I was unable to generate a response at this time. Please try again later."
        assert is_fallback_response(fallback)

    def test_real_answer_not_flagged_as_no_answer(self):
        from eval.answer_eval import is_no_answer_response

        real_answer = "Gradient descent is an iterative optimization algorithm used to minimize a loss function."
        assert not is_no_answer_response(real_answer)

    def test_no_answer_detection_with_all_phrases(self):
        from eval.answer_eval import NO_ANSWER_PHRASES, is_no_answer_response

        for phrase in NO_ANSWER_PHRASES:
            assert is_no_answer_response(f"Sorry, I {phrase} anything relevant."), \
                f"Phrase not detected: '{phrase}'"
