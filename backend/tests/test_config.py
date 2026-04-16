"""
Tests for LLM generator configuration and factory logic.

These tests verify that:
  1. create_generator() returns MockLLMGenerator when no API key is set.
  2. create_generator() returns OpenAIGenerator when OPENAI_API_KEY is present.
  3. create_generator() returns OpenAIGenerator when EMERGENT_LLM_KEY is present.
  4. create_generator() respects LLM_PROVIDER=mock override.
  5. OPENAI_MODEL / OPENAI_TIMEOUT_SECONDS / OPENAI_REASONING_EFFORT are plumbed through.
"""

import os
import pytest

# ─── helpers ─────────────────────────────────────────────────────────────────

def _clean_env(*keys: str):
    """Remove keys from os.environ for a clean slate."""
    for k in keys:
        os.environ.pop(k, None)


# ─── factory tests ───────────────────────────────────────────────────────────

class TestCreateGenerator:

    def setup_method(self):
        """Wipe all generator-related env vars before each test."""
        _clean_env(
            "LLM_PROVIDER",
            "OPENAI_API_KEY",
            "EMERGENT_LLM_KEY",
            "OPENAI_MODEL",
            "OPENAI_TIMEOUT_SECONDS",
            "OPENAI_REASONING_EFFORT",
        )

    def teardown_method(self):
        """Restore clean state after each test."""
        _clean_env(
            "LLM_PROVIDER",
            "OPENAI_API_KEY",
            "EMERGENT_LLM_KEY",
            "OPENAI_MODEL",
            "OPENAI_TIMEOUT_SECONDS",
            "OPENAI_REASONING_EFFORT",
        )

    def test_no_key_returns_mock(self):
        """No API key → MockLLMGenerator fallback."""
        from rag.generator import create_generator, MockLLMGenerator

        gen = create_generator()
        assert isinstance(gen, MockLLMGenerator), (
            "Expected MockLLMGenerator when no API key is configured"
        )

    def test_openai_key_returns_openai_generator(self):
        """OPENAI_API_KEY set → OpenAIGenerator."""
        from rag.generator import create_generator, OpenAIGenerator

        os.environ["OPENAI_API_KEY"] = "sk-test-123"
        gen = create_generator()
        assert isinstance(gen, OpenAIGenerator)
        assert gen.api_key == "sk-test-123"

    def test_emergent_key_returns_openai_generator(self):
        """EMERGENT_LLM_KEY set → OpenAIGenerator (uses universal key)."""
        from rag.generator import create_generator, OpenAIGenerator

        os.environ["EMERGENT_LLM_KEY"] = "sk-emergent-abc"
        gen = create_generator()
        assert isinstance(gen, OpenAIGenerator)
        assert gen.api_key == "sk-emergent-abc"

    def test_mock_provider_override(self):
        """LLM_PROVIDER=mock forces MockLLMGenerator even if key is set."""
        from rag.generator import create_generator, MockLLMGenerator

        os.environ["LLM_PROVIDER"] = "mock"
        os.environ["OPENAI_API_KEY"] = "sk-test-should-be-ignored"
        gen = create_generator()
        assert isinstance(gen, MockLLMGenerator)

    def test_model_env_var_propagated(self):
        """OPENAI_MODEL is forwarded to OpenAIGenerator."""
        from rag.generator import create_generator, OpenAIGenerator

        os.environ["OPENAI_API_KEY"] = "sk-test-123"
        os.environ["OPENAI_MODEL"] = "gpt-5.4-mini"
        gen = create_generator()
        assert isinstance(gen, OpenAIGenerator)
        assert gen.model == "gpt-5.4-mini"

    def test_default_model_is_gpt54mini(self):
        """Default model is gpt-5.4-mini when OPENAI_MODEL is not set."""
        from rag.generator import create_generator, OpenAIGenerator

        os.environ["OPENAI_API_KEY"] = "sk-test-123"
        gen = create_generator()
        assert isinstance(gen, OpenAIGenerator)
        assert gen.model == "gpt-5.4-mini"

    def test_timeout_env_var_propagated(self):
        """OPENAI_TIMEOUT_SECONDS is forwarded to OpenAIGenerator."""
        from rag.generator import create_generator, OpenAIGenerator

        os.environ["OPENAI_API_KEY"] = "sk-test-123"
        os.environ["OPENAI_TIMEOUT_SECONDS"] = "30"
        gen = create_generator()
        assert isinstance(gen, OpenAIGenerator)
        assert gen.timeout_seconds == 30

    def test_reasoning_effort_env_var_propagated(self):
        """OPENAI_REASONING_EFFORT is forwarded to OpenAIGenerator."""
        from rag.generator import create_generator, OpenAIGenerator

        os.environ["OPENAI_API_KEY"] = "sk-test-123"
        os.environ["OPENAI_REASONING_EFFORT"] = "medium"
        gen = create_generator()
        assert isinstance(gen, OpenAIGenerator)
        assert gen.reasoning_effort == "medium"

    def test_empty_reasoning_effort_is_none(self):
        """Empty OPENAI_REASONING_EFFORT is normalised to None."""
        from rag.generator import create_generator, OpenAIGenerator

        os.environ["OPENAI_API_KEY"] = "sk-test-123"
        os.environ["OPENAI_REASONING_EFFORT"] = ""
        gen = create_generator()
        assert isinstance(gen, OpenAIGenerator)
        assert gen.reasoning_effort is None


# ─── embedding config tests ──────────────────────────────────────────────────

class TestCreateEmbeddingModel:

    def setup_method(self):
        _clean_env(
            "EMBEDDING_PROVIDER",
            "EMBEDDING_MODEL",
            "EMBED_MODEL",
            "OPENAI_API_KEY",
            "EMERGENT_LLM_KEY",
        )

    def teardown_method(self):
        _clean_env(
            "EMBEDDING_PROVIDER",
            "EMBEDDING_MODEL",
            "EMBED_MODEL",
            "OPENAI_API_KEY",
            "EMERGENT_LLM_KEY",
        )

    def test_default_is_local(self):
        """No env vars → local SentenceTransformer."""
        from rag.embeddings import create_embedding_model, EmbeddingModel

        model = create_embedding_model()
        assert isinstance(model, EmbeddingModel)
        assert model.provider == "local"

    def test_openai_provider_no_key_falls_back_to_local(self):
        """EMBEDDING_PROVIDER=openai without key → graceful fallback to local."""
        from rag.embeddings import create_embedding_model, EmbeddingModel

        os.environ["EMBEDDING_PROVIDER"] = "openai"
        model = create_embedding_model()
        assert isinstance(model, EmbeddingModel)
        assert model.provider == "local"

    def test_local_model_name_from_embedding_model_env(self):
        """EMBEDDING_MODEL sets the SentenceTransformer model name."""
        from rag.embeddings import create_embedding_model, EmbeddingModel

        # Use the same model that's already loaded to avoid a slow download
        os.environ["EMBEDDING_MODEL"] = "all-MiniLM-L6-v2"
        model = create_embedding_model()
        assert isinstance(model, EmbeddingModel)
