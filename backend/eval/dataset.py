"""
eval/dataset.py
---------------
Dataset loading, schema validation, and helpers for the golden eval dataset.

Schema
------
Each evaluation example has the following fields:
  eval_id                   : Unique identifier (e.g. "E001")
  category                  : factual | multi_chunk | citation | no_answer | isolation
  difficulty                : easy | medium | hard
  course_ref                : Human-readable course reference resolved via manifest
  question                  : The evaluation question
  expected_source_filenames : Source filenames that SHOULD appear in retrieved chunks
  forbidden_source_filenames: Source filenames that MUST NOT appear (isolation tests)
  expected_answer_points    : Keywords/phrases expected in the generated answer
  expected_answer_behavior  : "answer" (expect real answer) | "no_answer" (expect "not found")
  tags                      : Optional tags for filtering
  notes                     : Human-readable explanation

Format Decision: JSON
---------------------
Chosen over YAML because:
1. Native Python support (no extra dependency)
2. Strict typing — no YAML implicit type coercion bugs
3. Git-diff friendly with consistent formatting
4. Schema validation possible with Pydantic without extra libs
5. Machine-readable by default, easier for CI pipelines
"""
import json
from pathlib import Path
from typing import List, Optional, Literal

from pydantic import BaseModel, Field, field_validator


DATASET_PATH = Path(__file__).parent / "data" / "golden_dataset.json"


class EvalExample(BaseModel):
    eval_id: str
    category: Literal["factual", "multi_chunk", "citation", "no_answer", "isolation"]
    difficulty: Literal["easy", "medium", "hard"]
    course_ref: str
    question: str
    expected_source_filenames: List[str] = Field(default_factory=list)
    forbidden_source_filenames: List[str] = Field(default_factory=list)
    expected_answer_points: List[str] = Field(default_factory=list)
    expected_answer_behavior: Literal["answer", "no_answer"] = "answer"
    tags: List[str] = Field(default_factory=list)
    notes: str = ""

    @field_validator("eval_id")
    @classmethod
    def eval_id_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("eval_id must not be empty")
        return v

    @field_validator("question")
    @classmethod
    def question_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("question must not be empty")
        return v

    @property
    def is_isolation(self) -> bool:
        return self.category == "isolation"

    @property
    def is_no_answer(self) -> bool:
        return self.expected_answer_behavior == "no_answer"


class EvalDataset(BaseModel):
    version: str = "1.0"
    description: str = ""
    dataset_format: str = ""
    created_at: str = ""
    examples: List[EvalExample]

    @classmethod
    def load(cls, path: Optional[str] = None) -> "EvalDataset":
        """Load and validate dataset from a JSON file."""
        fpath = Path(path) if path else DATASET_PATH
        if not fpath.exists():
            raise FileNotFoundError(f"Eval dataset not found: {fpath}")
        with open(fpath, encoding="utf-8") as f:
            data = json.load(f)
        return cls(**data)

    def by_category(self, category: str) -> List[EvalExample]:
        return [e for e in self.examples if e.category == category]

    def by_difficulty(self, difficulty: str) -> List[EvalExample]:
        return [e for e in self.examples if e.difficulty == difficulty]

    def by_tag(self, tag: str) -> List[EvalExample]:
        return [e for e in self.examples if tag in e.tags]

    def get(self, eval_id: str) -> Optional[EvalExample]:
        return next((e for e in self.examples if e.eval_id == eval_id), None)

    @property
    def eval_ids(self) -> List[str]:
        return [e.eval_id for e in self.examples]

    @property
    def category_counts(self) -> dict:
        from collections import Counter
        return dict(Counter(e.category for e in self.examples))


def load_manifest(manifest_path: Optional[str] = None) -> dict:
    """
    Load the course_ref → course_id mapping produced by seed_eval_data.py.
    Returns empty dict if manifest not found (seed not yet run).
    """
    fpath = Path(manifest_path) if manifest_path else Path(__file__).parent / "data" / "manifest.json"
    if not fpath.exists():
        return {}
    with open(fpath, encoding="utf-8") as f:
        return json.load(f)


def save_manifest(mapping: dict, manifest_path: Optional[str] = None) -> None:
    """Persist the course_ref → course_id mapping to disk."""
    fpath = Path(manifest_path) if manifest_path else Path(__file__).parent / "data" / "manifest.json"
    fpath.parent.mkdir(parents=True, exist_ok=True)
    with open(fpath, "w", encoding="utf-8") as f:
        json.dump(mapping, f, indent=2)
