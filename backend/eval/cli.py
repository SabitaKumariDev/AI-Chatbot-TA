"""
eval/cli.py
-----------
Command-line interface for ClassroomRAG evaluation.

Commands:
  seed      Seed fixture data for evaluation.
  run       Run full evaluation (retrieval + answer quality).
  retrieval Run retrieval-only evaluation (no LLM calls).
  compare   Compare a report against a saved baseline.
  baseline  Save or list baselines.

Examples:
  cd /app/backend

  # 1. Seed test data (first time, or to refresh)
  python -m eval.cli seed

  # 2. Run full evaluation
  python -m eval.cli run

  # 3. Run retrieval-only (no LLM API calls)
  python -m eval.cli retrieval

  # 4. Save current report as baseline
  python -m eval.cli baseline save --report eval/reports/eval_<run_id>.json --name v1

  # 5. Compare against baseline
  python -m eval.cli compare --report eval/reports/eval_<run_id>.json --baseline v1

  # 6. List baselines
  python -m eval.cli baseline list

  # 7. Run with LLM judge (optional)
  python -m eval.cli run --llm-judge

  # 8. Run specific eval IDs only
  python -m eval.cli run --ids E001 E002 E003
"""
import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from dotenv import load_dotenv
load_dotenv(ROOT_DIR / ".env")

DEFAULT_REPORTS_DIR = str(Path(__file__).parent / "reports")


def cmd_seed(args) -> None:
    """Seed fixture data."""
    from eval.seed_eval_data import seed
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    print("Seeding evaluation fixture data…")
    result = seed(instructor_email=args.email)
    print("\n✓ Seed complete:")
    print(json.dumps(result, indent=2))


def cmd_run(args) -> None:
    """Run full (retrieval + answer) evaluation."""
    asyncio.run(_async_run(args, retrieval_only=False))


def cmd_retrieval(args) -> None:
    """Run retrieval-only evaluation (no LLM calls)."""
    asyncio.run(_async_run(args, retrieval_only=True))


async def _async_run(args, retrieval_only: bool) -> None:
    from eval.dataset import EvalDataset, load_manifest
    from eval.runner import create_runner_from_env
    from eval.reporter import save_json_report, save_markdown_report

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(levelname)s %(name)s: %(message)s",
    )

    dataset_path = getattr(args, "dataset", None)
    dataset = EvalDataset.load(dataset_path)
    manifest = load_manifest()

    if not manifest:
        print(
            "WARNING: eval/data/manifest.json not found. "
            "Run `python -m eval.cli seed` first to seed fixture data.\n"
            "Continuing with empty manifest — retrieval will be skipped for all examples."
        )

    runner = create_runner_from_env()
    if retrieval_only:
        runner.generator = None

    eval_ids = getattr(args, "ids", None) or None
    k = getattr(args, "k", 5)
    use_llm_judge = getattr(args, "llm_judge", False)

    print(
        f"Running {'retrieval-only' if retrieval_only else 'full'} evaluation "
        f"({len(dataset.examples)} examples, k={k})…"
    )

    report = await runner.run_dataset(
        dataset=dataset,
        manifest=manifest,
        k=k,
        retrieval_only=retrieval_only,
        use_llm_judge=use_llm_judge,
        eval_ids=eval_ids,
    )

    # Compare against baseline if specified
    has_regression = False
    if getattr(args, "baseline", None):
        from eval.regression import compare_against_baseline, load_baseline
        from_path = getattr(args, "baseline_path", False)
        comparison = compare_against_baseline(
            current_report=report,
            baseline_name_or_path=args.baseline,
            from_path=from_path,
        )
        report["regression"] = comparison
        has_regression = comparison.get("has_regression", False)
        print(f"\nRegression: {comparison['summary']}")

    reports_dir = getattr(args, "report_dir", DEFAULT_REPORTS_DIR)
    run_id = report["run_id"]

    json_path = save_json_report(report, reports_dir, run_id)
    md_path = save_markdown_report(report, reports_dir, run_id)

    # Print summary to stdout
    s = report.get("summary", {})
    print("\n" + "=" * 60)
    print(f"Eval run: {run_id}")
    print(f"N examples: {s.get('n_examples')}")
    print(f"MRR:        {s.get('mrr')}")
    print(f"Hit@5:      {s.get('hit_5')}")
    print(f"Hit@1:      {s.get('hit_1')}")
    print(f"Recall:     {s.get('source_recall')}")
    print(f"KW Cov:     {s.get('keyword_coverage')}")
    print(f"No-Ans Acc: {s.get('no_answer_accuracy')}")
    print(f"Pass Rate:  {s.get('overall_pass_rate')}")
    print("=" * 60)
    print(f"\nReports:")
    print(f"  JSON: {json_path}")
    print(f"  MD:   {md_path}")

    # Exit with non-zero code if regression detected (for CI gates)
    if has_regression:
        print("\n⚠️  REGRESSION DETECTED — Exiting with code 1")
        sys.exit(1)


def cmd_compare(args) -> None:
    """Compare a JSON report against a saved baseline."""
    from eval.regression import compare_against_baseline

    with open(args.report, encoding="utf-8") as f:
        current_report = json.load(f)

    from_path = hasattr(args, "baseline_path") and args.baseline_path
    comparison = compare_against_baseline(
        current_report=current_report,
        baseline_name_or_path=args.baseline,
        from_path=from_path,
    )

    print("\n" + comparison["summary"])
    print(f"\nBaseline: {comparison['baseline_info']}")

    if comparison.get("regressions"):
        print("\nRegressions:")
        for r in comparison["regressions"]:
            print(f"  {r['metric']:30s}  {r['baseline']:.4f} → {r['current']:.4f}  ({r['delta']:+.4f})")

    if comparison.get("improvements"):
        print("\nImprovements:")
        for i in comparison["improvements"]:
            print(f"  {i['metric']:30s}  {i['baseline']:.4f} → {i['current']:.4f}  ({i['delta']:+.4f})")

    if comparison.get("has_regression"):
        sys.exit(1)  # Non-zero exit code for CI


def cmd_baseline(args) -> None:
    """Save or list baselines."""
    from eval.regression import save_baseline, list_baselines

    sub = args.baseline_cmd
    if sub == "list":
        names = list_baselines()
        if names:
            print("Saved baselines:")
            for n in names:
                print(f"  {n}")
        else:
            print("No baselines saved yet.")

    elif sub == "save":
        with open(args.report, encoding="utf-8") as f:
            report = json.load(f)
        path = save_baseline(report, args.name)
        print(f"✓ Baseline '{args.name}' saved to {path}")


# ─── Argument parser ──────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="ClassroomRAG Evaluation CLI",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--log-level", default="WARNING", help="Logging level")
    sub = parser.add_subparsers(dest="command")

    # seed
    p_seed = sub.add_parser("seed", help="Seed fixture data for evaluation")
    p_seed.add_argument(
        "--email", default="professor@classroom.edu",
        help="Instructor email to own the seeded courses",
    )

    # run (full)
    p_run = sub.add_parser("run", help="Run full evaluation (retrieval + answers)")
    p_run.add_argument("--dataset", default=None, help="Path to golden_dataset.json")
    p_run.add_argument("--k", type=int, default=5, help="Top-K for retrieval")
    p_run.add_argument("--llm-judge", action="store_true", help="Enable LLM faithfulness judge")
    p_run.add_argument("--ids", nargs="+", help="Specific eval_ids to run")
    p_run.add_argument("--baseline", default=None, help="Compare against this baseline name")
    p_run.add_argument("--report-dir", default=DEFAULT_REPORTS_DIR)
    p_run.add_argument("--log-level", default="WARNING")

    # retrieval
    p_ret = sub.add_parser("retrieval", help="Run retrieval-only evaluation")
    p_ret.add_argument("--dataset", default=None)
    p_ret.add_argument("--k", type=int, default=5)
    p_ret.add_argument("--ids", nargs="+")
    p_ret.add_argument("--baseline", default=None)
    p_ret.add_argument("--report-dir", default=DEFAULT_REPORTS_DIR)
    p_ret.add_argument("--log-level", default="WARNING")

    # compare
    p_cmp = sub.add_parser("compare", help="Compare a report against a baseline")
    p_cmp.add_argument("--report", required=True, help="Path to JSON report")
    p_cmp.add_argument("--baseline", required=True, help="Baseline name or path")
    p_cmp.add_argument("--baseline-path", action="store_true",
                       help="Treat --baseline as a file path instead of a name")

    # baseline
    p_base = sub.add_parser("baseline", help="Manage baselines")
    base_sub = p_base.add_subparsers(dest="baseline_cmd")
    base_sub.add_parser("list", help="List saved baselines")
    p_bsave = base_sub.add_parser("save", help="Save a report as a baseline")
    p_bsave.add_argument("--report", required=True, help="Path to JSON report to save")
    p_bsave.add_argument("--name", required=True, help="Baseline name")

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "seed":
        cmd_seed(args)
    elif args.command == "run":
        cmd_run(args)
    elif args.command == "retrieval":
        cmd_retrieval(args)
    elif args.command == "compare":
        cmd_compare(args)
    elif args.command == "baseline":
        cmd_baseline(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
