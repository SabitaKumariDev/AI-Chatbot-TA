"""
Tests for generator answer generation logic.

Covers:
  1. MockLLMGenerator – deterministic answers, citation extraction, empty context.
  2. OpenAIGenerator  – successful call, timeout, auth error, rate-limit error
     (all via mock so no real API call is made).
  3. BaseGenerator._extract_citations – deduplication behaviour.
"""

import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock, patch


# ─── MockLLMGenerator tests ──────────────────────────────────────────────────

class TestMockLLMGenerator:

    @pytest.mark.asyncio
    async def test_empty_context_returns_not_found(self):
        from rag.generator import MockLLMGenerator

        gen = MockLLMGenerator()
        answer, citations, tokens = await gen.generate_answer("What is X?", [])
        assert "not found" in answer.lower()
        assert citations == []
        assert tokens == 0

    @pytest.mark.asyncio
    async def test_returns_answer_and_citations(self):
        from rag.generator import MockLLMGenerator

        chunks = [
            {
                "text": "The mitochondria is the powerhouse of the cell.",
                "source_type": "pdf",
                "filename": "bio101.pdf",
                "page_number": 5,
            }
        ]
        gen = MockLLMGenerator()
        answer, citations, tokens = await gen.generate_answer("What is mitochondria?", chunks)

        assert len(answer) > 20
        assert len(citations) == 1
        assert citations[0].filename == "bio101.pdf"
        assert citations[0].page_number == 5
        assert tokens == 0

    @pytest.mark.asyncio
    async def test_citation_deduplication(self):
        """Same (filename, url, page) appears in multiple chunks → one citation."""
        from rag.generator import MockLLMGenerator

        chunks = [
            {"text": "Chunk A", "source_type": "pdf", "filename": "notes.pdf", "page_number": 1},
            {"text": "Chunk B", "source_type": "pdf", "filename": "notes.pdf", "page_number": 1},
            {"text": "Chunk C", "source_type": "pdf", "filename": "notes.pdf", "page_number": 2},
        ]
        gen = MockLLMGenerator()
        _, citations, _ = await gen.generate_answer("Q?", chunks)

        assert len(citations) == 2, (
            "Expected 2 unique citations (page 1 and page 2), "
            f"got {len(citations)}"
        )


# ─── OpenAIGenerator tests ───────────────────────────────────────────────────

_SAMPLE_CHUNKS = [
    {
        "text": "The speed of light is approximately 299,792 km/s.",
        "source_type": "txt",
        "filename": "physics_notes.txt",
        "page_number": None,
    }
]


class TestOpenAIGeneratorSuccess:

    @pytest.mark.asyncio
    async def test_successful_generation(self):
        """Happy-path: mocked LlmChat returns a valid string response."""
        from rag.generator import OpenAIGenerator

        mock_chat = MagicMock()
        mock_chat.with_model = MagicMock(return_value=mock_chat)
        mock_chat.send_message = AsyncMock(return_value="The speed of light is ~3×10⁸ m/s.")

        with patch("rag.generator.LlmChat", return_value=mock_chat), \
             patch("rag.generator._EMERGENT_AVAILABLE", True):

            gen = OpenAIGenerator(api_key="sk-test", model="gpt-5.4-mini")
            answer, citations, tokens = await gen.generate_answer(
                "What is the speed of light?", _SAMPLE_CHUNKS
            )

        assert "light" in answer.lower() or "3" in answer
        assert len(citations) == 1
        assert tokens > 0

    @pytest.mark.asyncio
    async def test_empty_context_returns_no_materials_message(self):
        """No chunks → no LLM call, returns 'no materials' message."""
        from rag.generator import OpenAIGenerator

        gen = OpenAIGenerator(api_key="sk-test")
        answer, citations, tokens = await gen.generate_answer("Q?", [])

        assert "no relevant materials" in answer.lower()
        assert citations == []
        assert tokens == 0


class TestOpenAIGeneratorTimeout:

    @pytest.mark.asyncio
    async def test_timeout_returns_fallback_answer(self):
        """asyncio.TimeoutError → FALLBACK_ANSWER, no exception raised."""
        from rag.generator import OpenAIGenerator, FALLBACK_ANSWER

        async def _slow_send(_msg):
            await asyncio.sleep(100)

        mock_chat = MagicMock()
        mock_chat.with_model = MagicMock(return_value=mock_chat)
        mock_chat.send_message = _slow_send

        with patch("rag.generator.LlmChat", return_value=mock_chat), \
             patch("rag.generator._EMERGENT_AVAILABLE", True):

            gen = OpenAIGenerator(api_key="sk-test", timeout_seconds=1)
            answer, citations, tokens = await gen.generate_answer(
                "What is X?", _SAMPLE_CHUNKS
            )

        assert answer == FALLBACK_ANSWER
        assert tokens == 0
        assert len(citations) == 1   # citations still extracted from chunks


class TestOpenAIGeneratorAuthError:

    @pytest.mark.asyncio
    async def test_invalid_api_key_returns_fallback(self):
        """Auth-related exception → FALLBACK_ANSWER, no exception raised."""
        from rag.generator import OpenAIGenerator, FALLBACK_ANSWER

        mock_chat = MagicMock()
        mock_chat.with_model = MagicMock(return_value=mock_chat)
        mock_chat.send_message = AsyncMock(
            side_effect=Exception("401 Unauthorized: Incorrect API key provided")
        )

        with patch("rag.generator.LlmChat", return_value=mock_chat), \
             patch("rag.generator._EMERGENT_AVAILABLE", True):

            gen = OpenAIGenerator(api_key="sk-invalid")
            answer, citations, tokens = await gen.generate_answer(
                "What is X?", _SAMPLE_CHUNKS
            )

        assert answer == FALLBACK_ANSWER
        assert tokens == 0

    @pytest.mark.asyncio
    async def test_rate_limit_returns_fallback(self):
        """Rate-limit exception → FALLBACK_ANSWER, no exception raised."""
        from rag.generator import OpenAIGenerator, FALLBACK_ANSWER

        mock_chat = MagicMock()
        mock_chat.with_model = MagicMock(return_value=mock_chat)
        mock_chat.send_message = AsyncMock(
            side_effect=Exception("429 Rate limit exceeded. Please retry after 60s.")
        )

        with patch("rag.generator.LlmChat", return_value=mock_chat), \
             patch("rag.generator._EMERGENT_AVAILABLE", True):

            gen = OpenAIGenerator(api_key="sk-test")
            answer, citations, tokens = await gen.generate_answer(
                "What is X?", _SAMPLE_CHUNKS
            )

        assert answer == FALLBACK_ANSWER
        assert tokens == 0


# ─── BaseGenerator._extract_citations ────────────────────────────────────────

class TestExtractCitations:

    def _make_generator(self):
        from rag.generator import MockLLMGenerator
        return MockLLMGenerator()

    def test_extracts_pdf_citation(self):
        from rag.generator import MockLLMGenerator
        gen = MockLLMGenerator()
        chunks = [{"text": "Hello", "source_type": "pdf", "filename": "doc.pdf", "page_number": 3}]
        cits = gen._extract_citations(chunks)
        assert len(cits) == 1
        assert cits[0].source_type == "pdf"
        assert cits[0].filename == "doc.pdf"
        assert cits[0].page_number == 3

    def test_snippet_truncated_at_150_chars(self):
        from rag.generator import MockLLMGenerator
        gen = MockLLMGenerator()
        long_text = "A" * 200
        chunks = [{"text": long_text, "source_type": "txt", "filename": "f.txt"}]
        cits = gen._extract_citations(chunks)
        assert cits[0].text_snippet.endswith("...")
        assert len(cits[0].text_snippet) == 153  # 150 + "..."

    def test_short_snippet_not_truncated(self):
        from rag.generator import MockLLMGenerator
        gen = MockLLMGenerator()
        short_text = "Short text."
        chunks = [{"text": short_text, "source_type": "txt", "filename": "f.txt"}]
        cits = gen._extract_citations(chunks)
        assert cits[0].text_snippet == short_text
