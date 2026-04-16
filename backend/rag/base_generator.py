"""
Abstract base interface for all LLM generator providers.

Any new provider (Anthropic, Gemini, local Ollama, etc.) must subclass
BaseGenerator and implement both `generate_answer` and `stream_answer`.
"""

from abc import ABC, abstractmethod
from typing import AsyncGenerator, Dict, List, Tuple

from models import Citation


class BaseGenerator(ABC):
    """
    Provider-agnostic interface for RAG answer generation.

    Contract
    --------
    generate_answer(question, context_chunks) -> (answer, citations, tokens_used)
    stream_answer(question, context_chunks)   -> AsyncGenerator yielding SSE dicts

    SSE event shapes
    ----------------
    Delta chunk  : {"delta": "<text>"}
    Final event  : {"done": True, "citations": [...], "sources_used": N, "tokens_used": N}
    """

    @abstractmethod
    async def generate_answer(
        self,
        question: str,
        context_chunks: List[Dict],
    ) -> Tuple[str, List[Citation], int]:
        """
        Generate a grounded answer from the retrieved context chunks.

        Returns (answer, citations, tokens_used).
        Implementations that cannot report exact token usage MUST return 0.
        """
        ...

    @abstractmethod
    async def stream_answer(
        self,
        question: str,
        context_chunks: List[Dict],
    ) -> AsyncGenerator[Dict, None]:
        """
        Stream the answer as an async generator of SSE-ready dicts.

        Yields delta chunks followed by a single terminal done event.
        """
        ...

    # ------------------------------------------------------------------
    # Shared helper – identical for every concrete provider
    # ------------------------------------------------------------------
    def _extract_citations(self, chunks: List[Dict]) -> List[Citation]:
        """
        Deduplicate and convert raw chunk metadata into Citation objects.
        Deduplication key: (filename, url, page_number).
        """
        citations: List[Citation] = []
        seen: set = set()
        for chunk in chunks:
            key = (
                chunk.get("filename", ""),
                chunk.get("url", ""),
                chunk.get("page_number"),
            )
            if key in seen:
                continue
            seen.add(key)
            text = chunk.get("text", "")
            citations.append(
                Citation(
                    source_type=chunk.get("source_type", "unknown"),
                    filename=chunk.get("filename"),
                    url=chunk.get("url"),
                    page_number=chunk.get("page_number"),
                    section=chunk.get("section"),
                    heading=chunk.get("heading"),
                    text_snippet=text[:150] + "..." if len(text) > 150 else text,
                )
            )
        return citations
