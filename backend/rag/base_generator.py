"""
Abstract base interface for all LLM generator providers.

Any new provider (Anthropic, Gemini, local Ollama, etc.) must subclass
BaseGenerator and implement `generate_answer`.
"""

from abc import ABC, abstractmethod
from typing import List, Dict, Tuple

from models import Citation


class BaseGenerator(ABC):
    """
    Provider-agnostic interface for RAG answer generation.

    Contract
    --------
    generate_answer(question, context_chunks) -> (answer, citations, tokens_used)

    - answer       : Natural-language response grounded in the provided chunks.
    - citations    : Deduplicated source references extracted from the chunks.
    - tokens_used  : Total tokens consumed by the LLM call.
                     Implementations that cannot report exact usage MUST return 0;
                     callers treat 0 as "unavailable" rather than "zero tokens".
    """

    @abstractmethod
    async def generate_answer(
        self,
        question: str,
        context_chunks: List[Dict],
    ) -> Tuple[str, List[Citation], int]:
        """Generate a grounded answer from the retrieved context chunks."""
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
