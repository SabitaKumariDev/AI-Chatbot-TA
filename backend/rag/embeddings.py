"""
Embedding model providers for ClassroomRAG.

Providers
---------
- EmbeddingModel       : Local SentenceTransformer (default, free, no API key).
- OpenAIEmbeddingModel : OpenAI text-embedding API (higher quality, requires key).

Factory
-------
Use `create_embedding_model()` to get the right provider from env config.

WARNING: Switching EMBEDDING_PROVIDER after documents have already been
ingested will cause dimension mismatches.  Reset the knowledge base
(POST /api/admin/reset) before changing this setting.
"""

import logging
import os
from typing import List

import numpy as np

logger = logging.getLogger(__name__)


class EmbeddingModel:
    """
    Local embedding model using SentenceTransformers.
    Free, runs entirely on-device, no API key required.
    Default model: all-MiniLM-L6-v2 (384 dimensions, fast).
    """

    def __init__(self, model_name: str = "all-MiniLM-L6-v2") -> None:
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model_name)
        self.dimension: int = self.model.get_sentence_embedding_dimension()
        self.provider = "local"
        logger.info(
            "EmbeddingModel loaded: %s (dim=%d)", model_name, self.dimension
        )

    def encode(self, texts: List[str]) -> np.ndarray:
        return self.model.encode(texts, show_progress_bar=False)

    def encode_single(self, text: str) -> List[float]:
        return self.model.encode([text], show_progress_bar=False)[0].tolist()


class OpenAIEmbeddingModel:
    """
    OpenAI API-based embedding model.

    Supported models
    ----------------
    text-embedding-3-small  : 1 536 dimensions, cost-effective.
    text-embedding-3-large  : 3 072 dimensions, highest quality.

    Requires OPENAI_API_KEY or EMERGENT_LLM_KEY in the environment.
    """

    _DIMENSIONS = {
        "text-embedding-3-small": 1536,
        "text-embedding-3-large": 3072,
    }

    def __init__(
        self,
        model_name: str = "text-embedding-3-small",
        api_key: str = "",
    ) -> None:
        try:
            import openai
        except ImportError as exc:
            raise ImportError(
                "openai package is required for EMBEDDING_PROVIDER=openai. "
                "Install it with: pip install openai"
            ) from exc

        self.model_name = model_name
        self.client = openai.OpenAI(api_key=api_key)
        self.dimension: int = self._DIMENSIONS.get(model_name, 1536)
        self.provider = "openai"
        logger.info(
            "OpenAIEmbeddingModel loaded: %s (dim=%d)", model_name, self.dimension
        )

    def encode(self, texts: List[str]) -> np.ndarray:
        response = self.client.embeddings.create(
            model=self.model_name, input=texts
        )
        vectors = [item.embedding for item in response.data]
        return np.array(vectors, dtype=np.float32)

    def encode_single(self, text: str) -> List[float]:
        response = self.client.embeddings.create(
            model=self.model_name, input=[text]
        )
        return response.data[0].embedding


def create_embedding_model():
    """
    Factory: return the correct embedding model from environment config.

    Config env vars
    ---------------
    EMBEDDING_PROVIDER   "local" | "openai"                   default: "local"
    EMBEDDING_MODEL      Model name                            default: depends on provider
    EMBED_MODEL          Legacy alias for EMBEDDING_MODEL (local only)
    OPENAI_API_KEY       OpenAI key (used when provider=openai)
    EMERGENT_LLM_KEY     Emergent universal key (fallback)
    """
    provider = os.environ.get("EMBEDDING_PROVIDER", "local").lower()

    if provider == "openai":
        model_name = os.environ.get("EMBEDDING_MODEL", "text-embedding-3-small")
        api_key = (
            os.environ.get("OPENAI_API_KEY")
            or os.environ.get("EMERGENT_LLM_KEY", "")
        )
        if not api_key:
            logger.warning(
                "EMBEDDING_PROVIDER=openai but no OPENAI_API_KEY or EMERGENT_LLM_KEY "
                "found. Falling back to local SentenceTransformer."
            )
            local_model = os.environ.get("EMBED_MODEL", "all-MiniLM-L6-v2")
            return EmbeddingModel(model_name=local_model)
        return OpenAIEmbeddingModel(model_name=model_name, api_key=api_key)

    # Default: local SentenceTransformer
    # Support both EMBEDDING_MODEL and legacy EMBED_MODEL
    model_name = (
        os.environ.get("EMBEDDING_MODEL")
        or os.environ.get("EMBED_MODEL", "all-MiniLM-L6-v2")
    )
    return EmbeddingModel(model_name=model_name)
