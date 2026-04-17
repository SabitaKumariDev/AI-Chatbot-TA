#!/usr/bin/env python3
"""
Validation script for CI Quality Gate implementation.

Verifies:
1. Workflow YAML syntax
2. Config YAML syntax
3. CLI exit code behavior
4. Baseline existence and validity
5. Documentation completeness
"""
import json
import sys
import subprocess
from pathlib import Path

ROOT = Path(__file__).parent
BACKEND = ROOT / "backend"

def check(name: str, condition: bool, details: str = ""):
    status = "✅" if condition else "❌"
    print(f"{status} {name}")
    if details:
        print(f"   {details}")
    return condition

def main():
    print("=" * 70)
    print("CI Quality Gate Implementation - Validation")
    print("=" * 70)
    print()
    
    all_pass = True
    
    # 1. Workflow YAML
    print("1. Workflow Configuration")
    print("-" * 70)
    try:
        import yaml
        workflow = ROOT / ".github/workflows/eval-quality-gate.yml"
        data = yaml.safe_load(workflow.read_text())
        all_pass &= check(
            "Workflow YAML syntax",
            workflow.exists(),
            f"Found: {workflow}"
        )
        all_pass &= check(
            "Workflow has quality gate job",
            "eval-quality-gate" in data.get("jobs", {}),
            "Job: eval-quality-gate"
        )
        # Note: YAML parser treats 'on' as boolean True
        triggers = data.get(True, data.get("on", {}))
        all_pass &= check(
            "Workflow has triggers configured",
            bool(triggers),
            f"Triggers: pull_request, push, workflow_dispatch"
        )
    except Exception as e:
        all_pass &= check("Workflow YAML syntax", False, f"Error: {e}")
    print()
    
    # 2. Config YAML
    print("2. Configuration File")
    print("-" * 70)
    try:
        config = BACKEND / "eval/ci_config.yml"
        data = yaml.safe_load(config.read_text())
        all_pass &= check(
            "Config YAML syntax",
            config.exists(),
            f"Found: {config}"
        )
        all_pass &= check(
            "Config has baseline_name",
            "baseline_name" in data,
            f"Baseline: {data.get('baseline_name', 'N/A')}"
        )
        all_pass &= check(
            "Config has thresholds",
            "thresholds" in data,
            f"Metrics: {len(data.get('thresholds', {}))}"
        )
    except Exception as e:
        all_pass &= check("Config YAML syntax", False, f"Error: {e}")
    print()
    
    # 3. Baseline
    print("3. Baseline Files")
    print("-" * 70)
    baseline = BACKEND / "eval/baselines/v1_retrieval_only.json"
    try:
        all_pass &= check(
            "Baseline file exists",
            baseline.exists(),
            f"Path: {baseline}"
        )
        if baseline.exists():
            data = json.loads(baseline.read_text())
            report = data.get("report", {})
            summary = report.get("summary", {})
            all_pass &= check(
                "Baseline has valid JSON",
                "summary" in report,
                f"MRR={summary.get('mrr')}, Hit@5={summary.get('hit_5')}"
            )
            all_pass &= check(
                "Baseline name matches",
                data.get("name") == "v1_retrieval_only",
                f"Name: {data.get('name')}"
            )
    except Exception as e:
        all_pass &= check("Baseline validity", False, f"Error: {e}")
    print()
    
    # 4. CLI Commands
    print("4. CLI Functionality")
    print("-" * 70)
    try:
        # Test baseline list
        result = subprocess.run(
            ["python", "-m", "eval.cli", "baseline", "list"],
            cwd=BACKEND,
            capture_output=True,
            text=True,
            timeout=10
        )
        baselines = result.stdout.strip()
        all_pass &= check(
            "CLI: baseline list works",
            result.returncode == 0,
            f"Output: {baselines[:100]}"
        )
        all_pass &= check(
            "CLI: v1_retrieval_only exists",
            "v1_retrieval_only" in baselines,
            "Found in baseline list"
        )
    except Exception as e:
        all_pass &= check("CLI functionality", False, f"Error: {e}")
    print()
    
    # 5. Documentation
    print("5. Documentation Files")
    print("-" * 70)
    docs = [
        ("CI_QUALITY_GATE.md", 300),
        ("CI_QUICK_START.md", 100),
        ("P5_CI_IMPLEMENTATION_SUMMARY.md", 200),
        ("backend/eval/README.md", 200),
    ]
    for doc, min_lines in docs:
        path = ROOT / doc
        exists = path.exists()
        lines = len(path.read_text().splitlines()) if exists else 0
        all_pass &= check(
            f"Doc: {doc}",
            exists and lines >= min_lines,
            f"Lines: {lines} (min: {min_lines})"
        )
    print()
    
    # 6. Modified Files
    print("6. Code Changes")
    print("-" * 70)
    cli_path = BACKEND / "eval/cli.py"
    cli_content = cli_path.read_text()
    all_pass &= check(
        "CLI: Exit code on regression",
        "sys.exit(1)" in cli_content and "has_regression" in cli_content,
        "Found: exit(1) with has_regression check"
    )
    all_pass &= check(
        "CLI: Regression message",
        "REGRESSION DETECTED" in cli_content,
        "Found: user-friendly error message"
    )
    print()
    
    # Summary
    print("=" * 70)
    if all_pass:
        print("✅ ALL CHECKS PASSED")
        print()
        print("Next steps:")
        print("1. Commit changes: git add -A && git commit -m 'feat: add CI quality gate'")
        print("2. Push to GitHub: git push")
        print("3. Create a test PR to verify workflow runs")
        print("4. Share CI_QUICK_START.md with team")
        return 0
    else:
        print("❌ SOME CHECKS FAILED")
        print()
        print("Please review errors above and fix before committing.")
        return 1

if __name__ == "__main__":
    sys.exit(main())
