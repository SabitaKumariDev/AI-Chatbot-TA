"""
Cross-encoder reranking for improved retrieval precision.

Uses a cross-encoder model to rerank initial retrieval results.
Cross-encoders score query-document pairs directly (not via embeddings),
providing better semantic matching at the cost of additional latency.
"""
import os
import logging
from typing import List, Dict
from sentence_transformers import CrossEncoder

logger = logging.getLogger(__name__)


class Reranker:
    """
    Reranks retrieval results using a cross-encoder model.
    
    Default model: cross-encoder/ms-marco-MiniLM-L-6-v2
    - Lightweight (80MB)
    - Fast inference (~10ms per pair on CPU)
    - Trained on MS MARCO passage ranking
    """
    
    def __init__(self, model_name: str = None):
        model_name = model_name or os.environ.get(
            "RERANK_MODEL",
            "cross-encoder/ms-marco-MiniLM-L-6-v2"
        )
        self.model_name = model_name
        self.model = None
        self._load_model()
    
    def _load_model(self):
        """Lazy load the cross-encoder model."""
        try:
            self.model = CrossEncoder(self.model_name, max_length=512)
            logger.info(
                "Reranker loaded: %s",
                self.model_name
            )
        except Exception as e:
            logger.error("Failed to load reranker: %s", e)
            self.model = None
    
    def rerank(
        self,
        query: str,
        documents: List[Dict],
        top_k: int = None
    ) -> List[Dict]:
        """
        Rerank documents using cross-encoder scores.
        
        Args:
            query: Search query
            documents: List of documents with 'text' field
            top_k: Number of top results to return (default: all)
        
        Returns:
            Reranked documents with 'rerank_score' field added
        """
        if not self.model or not documents:
            return documents
        
        try:
            # Create query-document pairs
            pairs = [[query, doc.get("text", "")] for doc in documents]
            
            # Score all pairs (batch inference)
            scores = self.model.predict(pairs, show_progress_bar=False)
            
            # Add rerank scores to documents
            for doc, score in zip(documents, scores):
                doc["rerank_score"] = float(score)
            
            # Sort by rerank score
            reranked = sorted(
                documents,
                key=lambda x: x.get("rerank_score", -999),
                reverse=True
            )
            
            # Return top_k if specified
            if top_k:
                reranked = reranked[:top_k]
            
            logger.debug(
                "Reranked %d documents, top score: %.3f",
                len(documents),
                reranked[0].get("rerank_score", 0) if reranked else 0
            )
            
            return reranked
            
        except Exception as e:
            logger.warning("Reranking failed: %s", e)
            return documents
    
    def is_enabled(self) -> bool:
        """Check if reranker is loaded and ready."""
        return self.model is not None
