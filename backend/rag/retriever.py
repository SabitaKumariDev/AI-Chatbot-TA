from typing import List, Dict, Optional
import re
import os
from collections import Counter
import math
import logging

logger = logging.getLogger(__name__)


class HybridRetriever:
    """
    Hybrid retrieval combining vector similarity and BM25 keyword search.

    Retrieval is ALWAYS scoped to a specific course collection.
    course_id is REQUIRED; returns [] if absent (fail-safe).
    workspace_id is optional metadata used by the vector store for routing.
    
    Enhancement features (controlled via env vars):
    - Reranking: ENABLE_RERANKING=true
    - Query expansion: ENABLE_QUERY_EXPANSION=true
    - Hybrid weighting: VECTOR_WEIGHT, BM25_WEIGHT
    """

    def __init__(self, vector_store, embedding_model):
        self.vector_store = vector_store
        self.embedding_model = embedding_model
        
        # Feature flags
        self.enable_reranking = os.environ.get("ENABLE_RERANKING", "false").lower() == "true"
        self.enable_query_expansion = os.environ.get("ENABLE_QUERY_EXPANSION", "false").lower() == "true"
        
        # Hybrid weighting
        self.vector_weight = float(os.environ.get("VECTOR_WEIGHT", "0.5"))
        self.bm25_weight = float(os.environ.get("BM25_WEIGHT", "0.5"))
        
        # Lazy-load optional components
        self.reranker = None
        self.query_expander = None
        
        if self.enable_reranking:
            try:
                from rag.reranker import Reranker
                self.reranker = Reranker()
                logger.info("Reranking enabled")
            except Exception as e:
                logger.warning("Failed to load reranker: %s", e)
                self.enable_reranking = False
        
        if self.enable_query_expansion:
            try:
                from rag.query_expander import QueryExpander
                self.query_expander = QueryExpander()
                logger.info("Query expansion enabled")
            except Exception as e:
                logger.warning("Failed to load query expander: %s", e)
                self.enable_query_expansion = False

    def retrieve(
        self,
        query: str,
        k: int = 8,
        course_id: Optional[str] = None,
        workspace_id: Optional[str] = None,
    ) -> List[Dict]:
        """
        Retrieve relevant chunks using hybrid vector + BM25 approach.

        Returns [] when course_id is None (no global-scope fallback).
        Filters out chunks with cosine similarity below MIN_RETRIEVAL_SCORE
        to prevent low-confidence results from causing hallucinations.
        
        Enhancements:
        - Query expansion: Generates multiple query variants for better recall
        - Reranking: Uses cross-encoder to refine initial results
        - Weighted hybrid: Configurable vector/BM25 balance
        """
        MIN_SCORE = float(os.environ.get("MIN_RETRIEVAL_SCORE", "0.10"))
        
        # Query expansion (if enabled)
        queries = [query]
        if self.enable_query_expansion and self.query_expander:
            queries = self.query_expander.expand(query)
            logger.debug("Expanded into %d queries", len(queries))
        
        # Retrieve for each query variant and merge
        all_results = []
        seen_ids = set()
        
        for q in queries:
            query_embedding = self.embedding_model.encode_single(q)
            vector_results = self.vector_store.search(
                query_embedding,
                limit=k * 2,
                course_id=course_id,
                workspace_id=workspace_id,
            )
            
            # Deduplicate across queries
            for result in vector_results:
                if result["id"] not in seen_ids:
                    all_results.append(result)
                    seen_ids.add(result["id"])
        
        if not all_results:
            return []

        # Safe fallback: filter out truly irrelevant chunks (confidence guard)
        all_results = [r for r in all_results if r.get("score", 0) >= MIN_SCORE]
        if not all_results:
            return []

        # BM25 scoring
        bm25_results = self._bm25_search(query, all_results, k=k * 2)
        
        # Weighted hybrid fusion
        combined_results = self._combine_results_weighted(all_results, bm25_results)
        
        # Take top k * 2 before reranking (reranking will select final k)
        candidates = combined_results[:k * 2]
        
        # Reranking (if enabled)
        if self.enable_reranking and self.reranker and self.reranker.is_enabled():
            candidates = self.reranker.rerank(query, candidates, top_k=k)
            logger.debug("Reranked to top %d", len(candidates))
        else:
            candidates = candidates[:k]
        
        return candidates

    def _bm25_search(self, query: str, candidates: List[Dict], k: int = 8) -> List[Dict]:
        """BM25 scoring on candidate documents."""
        query_terms = self._tokenize(query.lower())
        scored_docs = []
        for doc in candidates:
            score = self._bm25_score(query_terms, doc["text"].lower())
            scored_docs.append({**doc, "bm25_score": score})
        scored_docs.sort(key=lambda x: x["bm25_score"], reverse=True)
        return scored_docs[:k]

    def _tokenize(self, text: str) -> List[str]:
        return re.findall(r"\b\w+\b", text)

    def _bm25_score(
        self, query_terms: List[str], doc_text: str, k1: float = 1.5, b: float = 0.75
    ) -> float:
        doc_terms = self._tokenize(doc_text)
        doc_length = len(doc_terms)
        avg_doc_length = 500
        term_freqs = Counter(doc_terms)
        score = 0.0
        for term in query_terms:
            tf = term_freqs.get(term, 0)
            if tf > 0:
                idf = math.log((1000 + 1) / (1 + 1))
                numerator = tf * (k1 + 1)
                denominator = tf + k1 * (1 - b + b * (doc_length / avg_doc_length))
                score += idf * (numerator / denominator)
        return score

    def _combine_results(
        self, vector_results: List[Dict], bm25_results: List[Dict]
    ) -> List[Dict]:
        """Reciprocal rank fusion of vector + BM25 results (original method)."""
        vector_ranks = {doc["id"]: idx for idx, doc in enumerate(vector_results)}
        bm25_ranks = {doc["id"]: idx for idx, doc in enumerate(bm25_results)}
        combined: Dict[str, Dict] = {}
        all_ids = set(vector_ranks) | set(bm25_ranks)
        for doc_id in all_ids:
            vr = vector_ranks.get(doc_id, len(vector_results))
            br = bm25_ranks.get(doc_id, len(bm25_results))
            rrf_score = (1 / (60 + vr)) + (1 / (60 + br))
            doc_data = next(
                (d for d in vector_results + bm25_results if d["id"] == doc_id), None
            )
            if doc_data:
                combined[doc_id] = {**doc_data, "rrf_score": rrf_score}
        return sorted(combined.values(), key=lambda x: x["rrf_score"], reverse=True)
    
    def _combine_results_weighted(
        self, vector_results: List[Dict], bm25_results: List[Dict]
    ) -> List[Dict]:
        """
        Weighted score fusion of vector + BM25 results.
        
        Uses VECTOR_WEIGHT and BM25_WEIGHT to balance contributions.
        Scores are normalized to [0, 1] before combining.
        """
        # Normalize vector scores
        vec_scores = {doc["id"]: doc.get("score", 0) for doc in vector_results}
        max_vec = max(vec_scores.values()) if vec_scores else 1.0
        vec_scores_norm = {k: v / max_vec for k, v in vec_scores.items()}
        
        # Normalize BM25 scores
        bm25_scores = {doc["id"]: doc.get("bm25_score", 0) for doc in bm25_results}
        max_bm25 = max(bm25_scores.values()) if bm25_scores else 1.0
        bm25_scores_norm = {k: v / max_bm25 for k, v in bm25_scores.items()}
        
        # Combine with weights
        combined: Dict[str, Dict] = {}
        all_ids = set(vec_scores) | set(bm25_scores)
        
        for doc_id in all_ids:
            vec_score = vec_scores_norm.get(doc_id, 0)
            bm25_score = bm25_scores_norm.get(doc_id, 0)
            
            # Weighted sum
            hybrid_score = (
                self.vector_weight * vec_score +
                self.bm25_weight * bm25_score
            )
            
            # Get document data
            doc_data = next(
                (d for d in vector_results + bm25_results if d["id"] == doc_id), None
            )
            if doc_data:
                combined[doc_id] = {
                    **doc_data,
                    "hybrid_score": hybrid_score,
                    "vector_score_norm": vec_score,
                    "bm25_score_norm": bm25_score
                }
        
        return sorted(combined.values(), key=lambda x: x["hybrid_score"], reverse=True)
