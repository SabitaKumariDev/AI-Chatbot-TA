"""
LLM Generator providers for ClassroomRAG.

Providers
---------
- OpenAIGenerator : Real generation via OpenAI GPT (uses emergentintegrations).
- MockLLMGenerator: Deterministic mock for testing / offline fallback.

Factory
-------
Use `create_generator()` to get the right provider from environment config.
LLM_PROVIDER=mock  → MockLLMGenerator (no API key needed)
OPENAI_API_KEY or EMERGENT_LLM_KEY set → OpenAIGenerator
Otherwise          → MockLLMGenerator (with warning log)
"""

import asyncio
import logging
import os
import time
import uuid
from typing import AsyncGenerator, Dict, List, Optional, Tuple

from models import Citation
from rag.base_generator import BaseGenerator

logger = logging.getLogger(__name__)

# Lazy-loaded at first use so the module can be imported even if the
# library is absent (useful in pure-unit-test environments).
try:
    from emergentintegrations.llm.chat import LlmChat, UserMessage
    _EMERGENT_AVAILABLE = True
except ImportError:
    _EMERGENT_AVAILABLE = False
    logger.warning(
        "emergentintegrations not found. OpenAIGenerator will raise at runtime. "
        "Install with: pip install emergentintegrations "
        "--extra-index-url https://d33sy5i8bnduwe.cloudfront.net/simple/"
    )

# Returned verbatim when generation fails – keeps /api/ask working.
FALLBACK_ANSWER = (
    "I was unable to generate a response at this time. "
    "Please try again later."
)

# ─────────────────────────────────────────────────────────────────────────────
# OpenAI Generator
# ─────────────────────────────────────────────────────────────────────────────

class OpenAIGenerator(BaseGenerator):
    """
    RAG answer generator backed by OpenAI GPT via emergentintegrations.

    Each call creates a fresh LlmChat session (stateless) so there is no
    cross-request context leakage.  For multi-turn conversation persistence,
    handle history at the application layer and include it in the prompt.

    Parameters
    ----------
    api_key          : OpenAI API key or Emergent universal key.
    model            : Model name, e.g. "gpt-5.4-mini".
    timeout_seconds  : Hard timeout for the chat.send_message call.
    reasoning_effort : "low" | "medium" | "high" | None.
                       Applicable to o-series reasoning models only.
                       Stored for future use; has no effect on chat models.
    """

    # System prompt tuned for RAG — answer only from supplied context.
    _SYSTEM_PROMPT = (
        "You are a helpful teaching assistant for a university course. "
        "Answer the student's question using ONLY the provided course materials "
        "as context. Be concise, accurate, and cite sources by their [index] number "
        "when referencing specific material. "
        "If the answer cannot be found in the provided materials, clearly state: "
        "'I could not find this information in the uploaded course materials.'"
    )

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-5.4-mini",
        timeout_seconds: int = 60,
        reasoning_effort: Optional[str] = None,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.reasoning_effort = reasoning_effort
        logger.info(
            "OpenAIGenerator ready: model=%s timeout=%ds",
            model,
            timeout_seconds,
        )

    # ------------------------------------------------------------------
    # Prompt construction
    # ------------------------------------------------------------------

    def _build_context_block(self, chunks: List[Dict]) -> str:
        lines = ["Context from course materials:\n"]
        for i, chunk in enumerate(chunks, 1):
            source = chunk.get("filename") or chunk.get("url") or "unknown source"
            page = chunk.get("page_number")
            loc = f", page {page}" if page else ""
            lines.append(f"[{i}] (Source: {source}{loc})")
            lines.append(chunk.get("text", ""))
            lines.append("")
        return "\n".join(lines)

    def _build_prompt(self, question: str, context_block: str) -> str:
        return f"{context_block}\nStudent Question: {question}"

    # ------------------------------------------------------------------
    # Token estimation (rough: ~4 characters per token)
    # ------------------------------------------------------------------
    @staticmethod
    def _estimate_tokens(*texts: str) -> int:
        return sum(len(t) for t in texts) // 4

    # ------------------------------------------------------------------
    # Core generation
    # ------------------------------------------------------------------

    async def generate_answer(
        self,
        question: str,
        context_chunks: List[Dict],
    ) -> Tuple[str, List[Citation], int]:
        if not context_chunks:
            return (
                "No relevant materials were found to answer this question. "
                "If you recently uploaded course materials, they may still be processing — "
                "please try again in a few moments, or ensure a course is selected.",
                [],
                0,
            )

        if not _EMERGENT_AVAILABLE:
            raise RuntimeError(
                "emergentintegrations is not installed. "
                "Run: pip install emergentintegrations "
                "--extra-index-url https://d33sy5i8bnduwe.cloudfront.net/simple/"
            )

        context_block = self._build_context_block(context_chunks)
        prompt = self._build_prompt(question, context_block)
        citations = self._extract_citations(context_chunks)

        session_id = str(uuid.uuid4())
        chat = LlmChat(
            api_key=self.api_key,
            session_id=session_id,
            system_message=self._SYSTEM_PROMPT,
        ).with_model("openai", self.model)

        start = time.monotonic()

        try:
            response = await asyncio.wait_for(
                chat.send_message(UserMessage(text=prompt)),
                timeout=self.timeout_seconds,
            )
            latency_ms = (time.monotonic() - start) * 1000
            tokens_used = self._estimate_tokens(prompt, str(response))
            logger.info(
                "llm_call success | model=%s latency_ms=%.1f tokens_est=%d session=%s",
                self.model,
                latency_ms,
                tokens_used,
                session_id,
            )
            return str(response), citations, tokens_used

        except asyncio.TimeoutError:
            latency_ms = (time.monotonic() - start) * 1000
            logger.error(
                "llm_call timeout | model=%s elapsed_ms=%.1f limit_s=%d session=%s",
                self.model,
                latency_ms,
                self.timeout_seconds,
                session_id,
            )
            return FALLBACK_ANSWER, citations, 0

        except Exception as exc:
            latency_ms = (time.monotonic() - start) * 1000
            reason = str(exc)
            if any(k in reason.lower() for k in ("auth", "api key", "401", "unauthorized")):
                logger.error(
                    "llm_call auth_error | model=%s reason=%s session=%s",
                    self.model, reason, session_id,
                )
            elif any(k in reason.lower() for k in ("rate", "429", "quota")):
                logger.warning(
                    "llm_call rate_limit | model=%s reason=%s session=%s",
                    self.model, reason, session_id,
                )
            else:
                logger.error(
                    "llm_call error | model=%s latency_ms=%.1f reason=%s session=%s",
                    self.model, latency_ms, reason, session_id,
                )
            return FALLBACK_ANSWER, citations, 0


    # ------------------------------------------------------------------
    # Streaming generation
    # ------------------------------------------------------------------

    async def stream_answer(
        self,
        question: str,
        context_chunks: List[Dict],
    ) -> AsyncGenerator[Dict, None]:
        """
        Stream the answer token-by-token using litellm.acompletion(stream=True).

        Mirrors the exact proxy config used by emergentintegrations so that
        the Emergent universal key (sk-emergent-*) is routed correctly.
        """
        if not context_chunks:
            no_mat_msg = (
                "No relevant materials were found to answer this question. "
                "If you recently uploaded course materials, they may still be processing — "
                "please try again in a few moments, or ensure a course is selected."
            )
            yield {"delta": no_mat_msg}
            yield {"done": True, "citations": [], "sources_used": 0, "tokens_used": 0}
            return

        if not _EMERGENT_AVAILABLE:
            answer, citations, tokens = await self.generate_answer(question, context_chunks)
            yield {"delta": answer}
            yield {
                "done": True,
                "citations": [c.model_dump() for c in citations],
                "sources_used": len(citations),
                "tokens_used": tokens,
            }
            return

        import litellm
        from emergentintegrations.llm.utils import get_integration_proxy_url, get_app_identifier

        context_block = self._build_context_block(context_chunks)
        prompt = self._build_prompt(question, context_block)
        citations = self._extract_citations(context_chunks)

        messages = [
            {"role": "system", "content": self._SYSTEM_PROMPT},
            {"role": "user", "content": [{"type": "text", "text": prompt}]},
        ]

        is_emergent = self.api_key.startswith("sk-emergent-")
        params: Dict = {
            "messages": messages,
            "api_key": self.api_key,
            "stream": True,
        }

        if is_emergent:
            params["model"] = self.model
            params["api_base"] = get_integration_proxy_url() + "/llm"
            params["custom_llm_provider"] = "openai"
            app_id = get_app_identifier()
            if app_id:
                params["extra_headers"] = {"X-App-ID": app_id}
        else:
            params["model"] = f"openai/{self.model}"

        session_id = str(uuid.uuid4())
        start = time.monotonic()
        tokens_used = 0

        try:
            stream = await asyncio.wait_for(
                litellm.acompletion(**params),
                timeout=self.timeout_seconds,
            )

            async for chunk in stream:
                delta = chunk.choices[0].delta.content or ""
                if delta:
                    tokens_used += max(1, len(delta) // 4)
                    yield {"delta": delta}

            latency_ms = (time.monotonic() - start) * 1000
            logger.info(
                "llm_stream success | model=%s latency_ms=%.1f tokens_est=%d session=%s",
                self.model, latency_ms, tokens_used, session_id,
            )
            yield {
                "done": True,
                "citations": [c.model_dump() for c in citations],
                "sources_used": len(citations),
                "tokens_used": tokens_used,
            }

        except asyncio.TimeoutError:
            latency_ms = (time.monotonic() - start) * 1000
            logger.error(
                "llm_stream timeout | model=%s elapsed_ms=%.1f session=%s",
                self.model, latency_ms, session_id,
            )
            yield {"delta": FALLBACK_ANSWER}
            yield {
                "done": True,
                "citations": [c.model_dump() for c in citations],
                "sources_used": len(citations),
                "tokens_used": 0,
            }

        except Exception as exc:
            latency_ms = (time.monotonic() - start) * 1000
            logger.error(
                "llm_stream error | model=%s latency_ms=%.1f reason=%s session=%s",
                self.model, latency_ms, str(exc), session_id,
            )
            yield {"delta": FALLBACK_ANSWER}
            yield {
                "done": True,
                "citations": [c.model_dump() for c in citations],
                "sources_used": len(citations),
                "tokens_used": 0,
            }


# ─────────────────────────────────────────────────────────────────────────────
# Mock Generator  (keep for offline dev / unit tests)
# ─────────────────────────────────────────────────────────────────────────────

class MockLLMGenerator(BaseGenerator):
    """
    Deterministic mock generator — no API call, no keys required.

    Useful for:
    - Local development without API credentials.
    - Unit-test isolation (avoids network dependency).
    - Regression testing of the retrieval pipeline.
    """

    async def generate_answer(
        self,
        question: str,
        context_chunks: List[Dict],
    ) -> Tuple[str, List[Citation], int]:
        if not context_chunks:
            return "Not found in provided materials.", [], 0

        citations = self._extract_citations(context_chunks)
        answer = self._compose_answer(question, context_chunks, citations)
        return answer, citations, 0

    # ------------------------------------------------------------------
    # Deterministic answer assembly from retrieved text
    # ------------------------------------------------------------------

    @staticmethod
    def _clean_text(text: str) -> str:
        skip_fragments = [
            "chapter ", "these materials are ©", "any dissemination",
            "all rights reserved", "copyright", "page ", "table of contents",
        ]
        lines = [
            line.strip() for line in text.split("\n")
            if line.strip()
            and len(line.strip()) > 10
            and not any(f in line.lower() for f in skip_fragments)
        ]
        return " ".join(lines)

    def _compose_answer(
        self,
        question: str,
        chunks: List[Dict],
        citations: List[Citation],
    ) -> str:
        cleaned = [
            self._clean_text(c.get("text", "")[:200]) for c in chunks[:5]
        ]
        cleaned = [t for t in cleaned if len(t) > 50] or [
            c.get("text", "").strip()[:200] for c in chunks[:3]
        ]
        if not cleaned:
            return "Not found in provided materials."

        content = " ".join(cleaned[:2])
        if len(content) > 600:
            cut = content[:600].rfind(".")
            content = content[: cut + 1] if cut > 400 else content[:600] + "..."

        answer = f"Based on the course materials:\n\n{content}"

        unique_sources = list(
            {cit.filename or cit.url for cit in citations[:3] if cit.filename or cit.url}
        )
        if unique_sources:
            answer += f"\n\nSources: {', '.join(unique_sources[:2])}"
        return answer

    async def stream_answer(
        self,
        question: str,
        context_chunks: List[Dict],
    ) -> AsyncGenerator[Dict, None]:
        """Simulate streaming by yielding the mock answer word-by-word."""
        answer, citations, _ = await self.generate_answer(question, context_chunks)
        words = answer.split(" ")
        for i, word in enumerate(words):
            text = word if i == len(words) - 1 else word + " "
            yield {"delta": text}
            await asyncio.sleep(0.025)   # 25 ms per word — feels natural
        yield {
            "done": True,
            "citations": [c.model_dump() for c in citations],
            "sources_used": len(citations),
            "tokens_used": 0,
        }


# ─────────────────────────────────────────────────────────────────────────────
# Factory
# ─────────────────────────────────────────────────────────────────────────────

def create_generator() -> BaseGenerator:
    """
    Instantiate the correct generator from environment configuration.

    Resolution order
    ----------------
    1. LLM_PROVIDER=mock           → MockLLMGenerator (no key needed)
    2. OPENAI_API_KEY set          → OpenAIGenerator with that key
    3. EMERGENT_LLM_KEY set        → OpenAIGenerator with Emergent universal key
    4. Nothing configured          → MockLLMGenerator (logs a warning)

    Config env vars (all optional, sensible defaults supplied)
    ----------------------------------------------------------
    LLM_PROVIDER             "openai" | "mock"          default: "openai"
    OPENAI_API_KEY           Your OpenAI secret key
    EMERGENT_LLM_KEY         Emergent universal key (alternative to OPENAI_API_KEY)
    OPENAI_MODEL             Model name                  default: "gpt-5.4-mini"
    OPENAI_TIMEOUT_SECONDS   Hard timeout in seconds     default: 60
    OPENAI_REASONING_EFFORT  "low"|"medium"|"high"|""    default: unset
    """
    provider = os.environ.get("LLM_PROVIDER", "openai").lower()

    if provider == "mock":
        logger.info("Generator: MockLLMGenerator (LLM_PROVIDER=mock)")
        return MockLLMGenerator()

    api_key = (
        os.environ.get("OPENAI_API_KEY")
        or os.environ.get("EMERGENT_LLM_KEY", "")
    )

    if not api_key:
        logger.warning(
            "Generator: no OPENAI_API_KEY or EMERGENT_LLM_KEY found — "
            "falling back to MockLLMGenerator. Set one of these keys to enable "
            "real OpenAI generation."
        )
        return MockLLMGenerator()

    model = os.environ.get("OPENAI_MODEL", "gpt-5.4-mini")
    timeout = int(os.environ.get("OPENAI_TIMEOUT_SECONDS", "60"))
    reasoning_effort = os.environ.get("OPENAI_REASONING_EFFORT") or None

    logger.info(
        "Generator: OpenAIGenerator model=%s timeout=%ds reasoning_effort=%s",
        model,
        timeout,
        reasoning_effort,
    )
    return OpenAIGenerator(
        api_key=api_key,
        model=model,
        timeout_seconds=timeout,
        reasoning_effort=reasoning_effort,
    )
