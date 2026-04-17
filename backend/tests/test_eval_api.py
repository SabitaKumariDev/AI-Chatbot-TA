"""
tests/test_eval_api.py
----------------------
API integration tests for the P3 Evaluation Harness endpoints.

Tests:
  GET  /api/eval/dataset
  POST /api/eval/seed
  POST /api/eval/run  (retrieval_only=true)
  POST /api/eval/run  (retrieval_only=false)
  GET  /api/eval/baselines
  POST /api/eval/baselines/{name}
  GET  /api/eval/baselines/{name}
  POST /api/eval/compare
  No regression in existing endpoints (health, auth, ask)
"""
import os
import pytest
import requests
from pathlib import Path

# Load env
from dotenv import load_dotenv
_backend_root = Path(__file__).parent.parent
load_dotenv(_backend_root / ".env")
_frontend_env = _backend_root.parent / "frontend" / ".env"
if _frontend_env.exists():
    load_dotenv(str(_frontend_env), override=False)

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "").rstrip("/")

PROFESSOR_EMAIL = "professor@classroom.edu"
PROFESSOR_PASSWORD = "ProfPass123!"


@pytest.fixture(scope="module")
def prof_token():
    """Get professor auth token once for the module."""
    resp = requests.post(
        f"{BASE_URL}/api/auth/login",
        json={"email": PROFESSOR_EMAIL, "password": PROFESSOR_PASSWORD},
        timeout=10,
    )
    if resp.status_code != 200:
        pytest.skip(f"Auth failed ({resp.status_code}) — skipping authenticated tests")
    data = resp.json()
    token = data.get("access_token") or data.get("token")
    if not token:
        pytest.skip("No token in login response")
    return token


@pytest.fixture(scope="module")
def auth_headers(prof_token):
    return {"Authorization": f"Bearer {prof_token}"}


# ─── Regression: existing endpoints ───────────────────────────────────────────

class TestExistingEndpointsNotBroken:
    """Verify that adding eval routes did NOT break existing endpoints."""

    def test_health_endpoint(self):
        """GET /api/health should return 200."""
        resp = requests.get(f"{BASE_URL}/api/health", timeout=10)
        assert resp.status_code == 200

    def test_auth_login_professor(self):
        """POST /api/auth/login with valid credentials should return 200."""
        resp = requests.post(
            f"{BASE_URL}/api/auth/login",
            json={"email": PROFESSOR_EMAIL, "password": PROFESSOR_PASSWORD},
            timeout=10,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "access_token" in data or "token" in data


# ─── GET /api/eval/dataset ────────────────────────────────────────────────────

class TestGetDataset:
    """GET /api/eval/dataset — returns golden dataset with 10 examples."""

    def test_status_200(self):
        resp = requests.get(f"{BASE_URL}/api/eval/dataset", timeout=10)
        assert resp.status_code == 200

    def test_has_10_examples(self):
        resp = requests.get(f"{BASE_URL}/api/eval/dataset", timeout=10)
        data = resp.json()
        assert data["n_examples"] == 10

    def test_version_1_0(self):
        resp = requests.get(f"{BASE_URL}/api/eval/dataset", timeout=10)
        data = resp.json()
        assert data["version"] == "1.0"

    def test_has_examples_array(self):
        resp = requests.get(f"{BASE_URL}/api/eval/dataset", timeout=10)
        data = resp.json()
        assert isinstance(data["examples"], list)
        assert len(data["examples"]) == 10

    def test_all_examples_have_eval_id(self):
        resp = requests.get(f"{BASE_URL}/api/eval/dataset", timeout=10)
        data = resp.json()
        for ex in data["examples"]:
            assert "eval_id" in ex
            assert ex["eval_id"].strip()

    def test_category_counts_present(self):
        resp = requests.get(f"{BASE_URL}/api/eval/dataset", timeout=10)
        data = resp.json()
        counts = data["category_counts"]
        assert "factual" in counts
        assert "no_answer" in counts
        assert "isolation" in counts


# ─── POST /api/eval/seed ──────────────────────────────────────────────────────

class TestSeedEvalData:
    """POST /api/eval/seed — seeds fixture course data (idempotent)."""

    def test_seed_returns_200(self):
        resp = requests.post(
            f"{BASE_URL}/api/eval/seed",
            params={"email": PROFESSOR_EMAIL},
            timeout=60,
        )
        assert resp.status_code == 200

    def test_seed_returns_status_ok(self):
        resp = requests.post(
            f"{BASE_URL}/api/eval/seed",
            params={"email": PROFESSOR_EMAIL},
            timeout=60,
        )
        data = resp.json()
        assert data["status"] == "ok"

    def test_seed_has_manifest_in_result(self):
        resp = requests.post(
            f"{BASE_URL}/api/eval/seed",
            params={"email": PROFESSOR_EMAIL},
            timeout=60,
        )
        data = resp.json()
        seeded = data.get("seeded", {})
        assert "manifest" in seeded
        assert "eval_ml_fundamentals" in seeded["manifest"]
        assert "eval_history_course" in seeded["manifest"]

    def test_seed_is_idempotent(self):
        """Calling seed twice should not error — idempotent."""
        resp1 = requests.post(
            f"{BASE_URL}/api/eval/seed",
            params={"email": PROFESSOR_EMAIL},
            timeout=60,
        )
        resp2 = requests.post(
            f"{BASE_URL}/api/eval/seed",
            params={"email": PROFESSOR_EMAIL},
            timeout=60,
        )
        assert resp1.status_code == 200
        assert resp2.status_code == 200


# ─── POST /api/eval/run (retrieval_only=true) ─────────────────────────────────

class TestRunEvalRetrievalOnly:
    """POST /api/eval/run with retrieval_only=true."""

    @pytest.fixture(scope="class")
    def retrieval_report(self):
        resp = requests.post(
            f"{BASE_URL}/api/eval/run",
            json={"k": 5, "retrieval_only": True, "use_llm_judge": False},
            timeout=120,
        )
        assert resp.status_code == 200, f"Run failed: {resp.text[:500]}"
        return resp.json()

    def test_status_200(self, retrieval_report):
        assert retrieval_report is not None

    def test_has_run_id(self, retrieval_report):
        assert "run_id" in retrieval_report
        assert retrieval_report["run_id"].startswith("eval_")

    def test_has_summary(self, retrieval_report):
        assert "summary" in retrieval_report
        summary = retrieval_report["summary"]
        assert "mrr" in summary
        assert "hit_5" in summary
        assert "overall_pass_rate" in summary

    def test_mrr_is_1(self, retrieval_report):
        """MRR should be 1.0 since all factual/multi_chunk/citation examples retrieve correct sources."""
        summary = retrieval_report["summary"]
        assert summary["mrr"] == 1.0, f"Expected MRR=1.0, got {summary['mrr']}"

    def test_hit5_is_1(self, retrieval_report):
        """Hit@5 should be 1.0."""
        summary = retrieval_report["summary"]
        assert summary["hit_5"] == 1.0, f"Expected Hit@5=1.0, got {summary['hit_5']}"

    def test_n_examples_is_10(self, retrieval_report):
        summary = retrieval_report["summary"]
        assert summary["n_examples"] == 10

    def test_has_per_example_results(self, retrieval_report):
        assert "per_example" in retrieval_report
        assert len(retrieval_report["per_example"]) == 10

    def test_has_failure_analysis(self, retrieval_report):
        assert "failure_analysis" in retrieval_report
        fa = retrieval_report["failure_analysis"]
        assert "retrieval_miss" in fa

    def test_retrieval_only_no_answers(self, retrieval_report):
        """In retrieval_only mode, all answers should be None."""
        for ex in retrieval_report["per_example"]:
            assert ex["answer"] is None, f"{ex['eval_id']}: answer should be None in retrieval_only mode"

    def test_isolation_passes(self, retrieval_report):
        """E010 (isolation test) should have isolation_pass=True."""
        e010 = next((e for e in retrieval_report["per_example"] if e["eval_id"] == "E010"), None)
        assert e010 is not None
        assert e010["isolation_pass"] is True, f"E010 isolation should pass: retrieved {e010.get('retrieved_sources')}"


# ─── POST /api/eval/run (retrieval_only=false, limited subset) ────────────────

class TestRunEvalFull:
    """POST /api/eval/run with retrieval_only=false (runs with LLM answer generation)."""

    @pytest.fixture(scope="class")
    def full_report(self):
        # Run on a small subset to avoid long LLM waits (E001 + E008)
        resp = requests.post(
            f"{BASE_URL}/api/eval/run",
            json={
                "k": 5,
                "retrieval_only": False,
                "use_llm_judge": False,
                "eval_ids": ["E001", "E008"],
            },
            timeout=180,
        )
        assert resp.status_code == 200, f"Full run failed: {resp.text[:500]}"
        return resp.json()

    def test_status_200(self, full_report):
        assert full_report is not None

    def test_n_examples_correct(self, full_report):
        summary = full_report["summary"]
        assert summary["n_examples"] == 2

    def test_e001_has_answer(self, full_report):
        """E001 (factual) should have a non-null answer in full mode."""
        e001 = next((e for e in full_report["per_example"] if e["eval_id"] == "E001"), None)
        assert e001 is not None
        # Answer should be populated (not None)
        assert e001["answer"] is not None, "E001 should have an answer in full eval mode"
        assert e001["answer_skipped"] is False

    def test_e008_no_answer_behavior(self, full_report):
        """E008 (no_answer) should have an answer but indicate not found."""
        e008 = next((e for e in full_report["per_example"] if e["eval_id"] == "E008"), None)
        assert e008 is not None
        # Answer should be generated but it's expected to be a no-answer
        # The answer field should NOT be None in full eval mode
        assert e008["answer"] is not None


# ─── GET /api/eval/baselines ──────────────────────────────────────────────────

class TestListBaselines:
    """GET /api/eval/baselines — lists saved baselines."""

    def test_status_200(self):
        resp = requests.get(f"{BASE_URL}/api/eval/baselines", timeout=10)
        assert resp.status_code == 200

    def test_returns_baselines_list(self):
        resp = requests.get(f"{BASE_URL}/api/eval/baselines", timeout=10)
        data = resp.json()
        assert "baselines" in data
        assert isinstance(data["baselines"], list)

    def test_v1_retrieval_only_present(self):
        """The pre-saved baseline 'v1_retrieval_only' should be listed."""
        resp = requests.get(f"{BASE_URL}/api/eval/baselines", timeout=10)
        data = resp.json()
        assert "v1_retrieval_only" in data["baselines"], (
            f"Expected 'v1_retrieval_only' in baselines, got {data['baselines']}"
        )


# ─── POST/GET /api/eval/baselines/{name} ─────────────────────────────────────

class TestSaveAndLoadBaseline:
    """POST and GET /api/eval/baselines/{name}."""

    TEST_BASELINE_NAME = "TEST_api_test_baseline"

    def _make_report(self):
        return {
            "run_id": "test_api_run",
            "summary": {
                "mrr": 0.9,
                "hit_1": 0.9,
                "hit_5": 1.0,
                "source_recall": 0.95,
                "keyword_coverage": 0.7,
                "no_answer_accuracy": 0.9,
                "isolation_pass_rate": 1.0,
                "overall_pass_rate": 0.8,
                "n_examples": 10,
            },
        }

    def test_save_baseline_status_200(self):
        resp = requests.post(
            f"{BASE_URL}/api/eval/baselines/{self.TEST_BASELINE_NAME}",
            json={"report": self._make_report()},
            timeout=10,
        )
        assert resp.status_code == 200

    def test_save_baseline_response_has_name(self):
        resp = requests.post(
            f"{BASE_URL}/api/eval/baselines/{self.TEST_BASELINE_NAME}",
            json={"report": self._make_report()},
            timeout=10,
        )
        data = resp.json()
        assert data["status"] == "saved"
        assert data["name"] == self.TEST_BASELINE_NAME

    def test_get_saved_baseline_status_200(self):
        # First save
        requests.post(
            f"{BASE_URL}/api/eval/baselines/{self.TEST_BASELINE_NAME}",
            json={"report": self._make_report()},
            timeout=10,
        )
        # Then load
        resp = requests.get(
            f"{BASE_URL}/api/eval/baselines/{self.TEST_BASELINE_NAME}",
            timeout=10,
        )
        assert resp.status_code == 200

    def test_get_saved_baseline_has_report(self):
        # First save
        requests.post(
            f"{BASE_URL}/api/eval/baselines/{self.TEST_BASELINE_NAME}",
            json={"report": self._make_report()},
            timeout=10,
        )
        resp = requests.get(
            f"{BASE_URL}/api/eval/baselines/{self.TEST_BASELINE_NAME}",
            timeout=10,
        )
        data = resp.json()
        assert "report" in data
        assert data["name"] == self.TEST_BASELINE_NAME

    def test_get_nonexistent_baseline_404(self):
        resp = requests.get(
            f"{BASE_URL}/api/eval/baselines/__nonexistent_baseline_xyz__",
            timeout=10,
        )
        assert resp.status_code == 404


# ─── POST /api/eval/compare ───────────────────────────────────────────────────

class TestCompareBaseline:
    """POST /api/eval/compare — compares report against baseline."""

    COMPARE_BASELINE_NAME = "TEST_compare_baseline"

    def _make_report(self, mrr=0.9, hit_5=0.9):
        return {
            "run_id": "compare_test_run",
            "summary": {
                "mrr": mrr,
                "hit_1": 0.8,
                "hit_5": hit_5,
                "source_recall": 0.9,
                "keyword_coverage": 0.7,
                "no_answer_accuracy": 0.9,
                "isolation_pass_rate": 1.0,
                "overall_pass_rate": 0.85,
                "n_examples": 10,
            },
        }

    @pytest.fixture(autouse=True)
    def setup_baseline(self):
        """Pre-create the test baseline before each compare test."""
        requests.post(
            f"{BASE_URL}/api/eval/baselines/{self.COMPARE_BASELINE_NAME}",
            json={"report": self._make_report(mrr=0.9, hit_5=0.9)},
            timeout=10,
        )

    def test_compare_no_regression(self):
        """Identical metrics → no regression."""
        resp = requests.post(
            f"{BASE_URL}/api/eval/compare",
            json={
                "current_report": self._make_report(mrr=0.9, hit_5=0.9),
                "baseline_name": self.COMPARE_BASELINE_NAME,
            },
            timeout=10,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["has_regression"] is False

    def test_compare_detects_regression(self):
        """MRR drop of 0.3 should trigger regression."""
        resp = requests.post(
            f"{BASE_URL}/api/eval/compare",
            json={
                "current_report": self._make_report(mrr=0.6, hit_5=0.9),
                "baseline_name": self.COMPARE_BASELINE_NAME,
            },
            timeout=10,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["has_regression"] is True
        metrics = [r["metric"] for r in data["regressions"]]
        assert "mrr" in metrics

    def test_compare_has_summary_string(self):
        resp = requests.post(
            f"{BASE_URL}/api/eval/compare",
            json={
                "current_report": self._make_report(mrr=0.5, hit_5=0.5),
                "baseline_name": self.COMPARE_BASELINE_NAME,
            },
            timeout=10,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "summary" in data
        assert isinstance(data["summary"], str)

    def test_compare_nonexistent_baseline_404(self):
        resp = requests.post(
            f"{BASE_URL}/api/eval/compare",
            json={
                "current_report": self._make_report(),
                "baseline_name": "__nonexistent_for_compare__",
            },
            timeout=10,
        )
        assert resp.status_code == 404
