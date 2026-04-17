"""
eval/answer_eval.py
-------------------
Deterministic answer quality evaluation.

Checks implemented (all deterministic):
- keyword_coverage    : Fraction of expected answer points found in answer text.
- is_no_answer        : Whether the answer contains "not found" phrases.
- no_answer_correct   : Whether no-answer behavior matches expected_answer_behavior.
- has_citations       : Whether citation markers [N] appear in the answer.
- is_fallback         : Whether the system returned the generic fallback error message.
- compute_answer_score: Aggregate all checks into a single result dict.

Optional LLM judge (disabled by default):
- llm_judge_groundedness: Calls an LLM to score faithfulness. Only runs
  when use_llm_judge=True is passed to compute_answer_score().
  Requires EMERGENT_LLM_KEY or OPENAI_API_KEY in environment.
  Results are labeled "llm_judge_*" so they are clearly distinguished.

Design: Prefer deterministic checks. The LLM judge is additive — it does not
replace keyword checks and is clearly marked in reports.
"""
import asyncio
import logging
import os
import re
from typing import List, Optional

logger = logging.getLogger(__name__)


# ─── Phrase lists ─────────────────────────────────────────────────────────────

NO_ANSWER_PHRASES: List[str] = [
    "could not find",
    "cannot find",
    "not found in",
    "no relevant material",
    "no relevant materials",
    "insufficient evidence",
    "unable to find",
    "not available in",
    "i was unable to",
    "no information",
    "i could not find",
    "i'm unable to find",
    "not in the uploaded",
    "not in the course materials",
    "not covered in",
    "doesn't appear to be covered",
]

# The verbatim fallback message emitted by generator.py when API fails
FALLBACK_MESSAGE_FRAGMENT = "i was unable to generate a response"

NO_MATERIALS_FRAGMENT = "no relevant materials were found"


# ─── Individual checks ────────────────────────────────────────────────────────

def keyword_coverage(answer: str, expected_points: List[str]) -> float:
    """
    Return the fraction of expected answer points found in the answer.

    Matching is case-insensitive substring search.
    Returns 1.0 when expected_points is empty (trivially perfect).
    """
    if not expected_points:
        return 1.0
    answer_lower = answer.lower()
    found = sum(1 for point in expected_points if point.lower() in answer_lower)
    return round(found / len(expected_points), 4)


def is_no_answer_response(answer: str) -> bool:
    """
    Return True if the answer indicates that relevant information was not found.
    Uses a curated phrase list (case-insensitive).
    """
    answer_lower = answer.lower()
    return any(phrase in answer_lower for phrase in NO_ANSWER_PHRASES)


def is_fallback_response(answer: str) -> bool:
    """Return True if the answer is the system's generic error/fallback message."""
    answer_lower = answer.lower()
    return (
        FALLBACK_MESSAGE_FRAGMENT in answer_lower
        or NO_MATERIALS_FRAGMENT in answer_lower
    )


def has_citations(answer: str) -> bool:
    """Return True if the answer contains citation markers like [1] or [2]."""
    return bool(re.search(r"\[\d+\]", answer))


def no_answer_correct(answer: str, expected_behavior: str) -> bool:
    """
    Return True if the answer's "not-found" status matches what was expected.

    expected_behavior == "no_answer" → we WANT a no-answer response.
    expected_behavior == "answer"    → we DON'T want a no-answer response.
    """
    answer_says_not_found = is_no_answer_response(answer)
    if expected_behavior == "no_answer":
        return answer_says_not_found
    return not answer_says_not_found


# ─── Aggregate scorer ────────────────────────────────────────────────────────

def compute_answer_score(
    answer: str,
    expected_points: List[str],
    expected_behavior: str,
    use_llm_judge: bool = False,
    context_chunks: Optional[List[dict]] = None,
) -> dict:
    """
    Compute all deterministic answer quality metrics.

    Parameters
    ----------
    answer            : Generated answer text.
    expected_points   : Keywords/phrases expected in the answer.
    expected_behavior : "answer" | "no_answer".
    use_llm_judge     : If True, also run LLM-based groundedness scoring.
    context_chunks    : Retrieved chunks (used by LLM judge for faithfulness).

    Returns
    -------
    dict with keys:
      keyword_coverage      float [0,1]
      no_answer_correct     bool
      has_citations         bool
      is_no_answer_response bool
      is_fallback           bool
      llm_judge_score       float | None  (only if use_llm_judge=True)
      llm_judge_reasoning   str   | None
    """
    kw_cov = keyword_coverage(answer, expected_points)
    na_correct = no_answer_correct(answer, expected_behavior)
    cit = has_citations(answer)
    is_na = is_no_answer_response(answer)
    is_fb = is_fallback_response(answer)

    result = {
        "keyword_coverage": kw_cov,
        "no_answer_correct": na_correct,
        "has_citations": cit,
        "is_no_answer_response": is_na,
        "is_fallback": is_fb,
        "llm_judge_score": None,
        "llm_judge_reasoning": None,
    }

    if use_llm_judge and context_chunks and not is_na and not is_fb:
        try:
            judge_result = asyncio.get_event_loop().run_until_complete(
                _llm_judge_groundedness(answer, context_chunks)
            )
            result["llm_judge_score"] = judge_result.get("score")
            result["llm_judge_reasoning"] = judge_result.get("reasoning")
        except Exception as exc:
            logger.warning("LLM judge failed: %s", exc)

    return result


# ─── Optional LLM judge ──────────────────────────────────────────────────────

_LLM_JUDGE_PROMPT = """You are an evaluation assistant for a RAG (retrieval-augmented generation) system.

Given the retrieved context and generated answer below, score the answer's groundedness on a scale of 0 to 1:
- 1.0 = Every claim in the answer is directly supported by the retrieved context.
- 0.5 = Some claims are supported; others are extrapolated or vague.
- 0.0 = The answer contradicts or ignores the context entirely.

Respond in JSON format only:
{{"score": <float 0-1>, "reasoning": "<one sentence explaining your score>"}}

Retrieved context:
{context}

Generated answer:
{answer}
"""


async def _llm_judge_groundedness(answer: str, context_chunks: List[dict]) -> dict:
    """
    Optional LLM-based faithfulness scoring.

    Only called when use_llm_judge=True AND context_chunks are available.
    Uses the same Emergent universal key as the main generator.
    Requires: pip install emergentintegrations
    """
    try:
        from emergentintegrations.llm.chat import LlmChat, UserMessage
    except ImportError:
        return {"score": None, "reasoning": "emergentintegrations not installed"}

    api_key = os.environ.get("OPENAI_API_KEY") or os.environ.get("EMERGENT_LLM_KEY", "")
    if not api_key:
        return {"score": None, "reasoning": "No API key available"}

    model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
    context_text = "\n\n".join(
        f"[{i+1}] {chunk.get('text', '')[:300]}"
        for i, chunk in enumerate(context_chunks[:5])
    )
    prompt = _LLM_JUDGE_PROMPT.format(context=context_text, answer=answer[:1000])

    import uuid
    import json as _json

    try:
        chat = LlmChat(
            api_key=api_key,
            session_id=str(uuid.uuid4()),
            system_message="You are a strict evaluation assistant. Always respond in valid JSON.",
        ).with_model("openai", model)

        response = await asyncio.wait_for(
            chat.send_message(UserMessage(text=prompt)),
            timeout=30,
        )
        parsed = _json.loads(str(response))
        return {
            "score": float(parsed.get("score", 0)),
            "reasoning": str(parsed.get("reasoning", "")),
        }
    except Exception as exc:
        logger.warning("LLM judge response parse error: %s", exc)
        return {"score": None, "reasoning": f"parse error: {exc}"}
