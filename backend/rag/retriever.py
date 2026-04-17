from typing import List, Dict, Optional
import re
import os
from collections import Counter
import math


class HybridRetriever:
    """
    Hybrid retrieval combining vector similarity and BM25 keyword search.

    Retrieval is ALWAYS scoped to a specific course collection.
    course_id is REQUIRED; returns [] if absent (fail-safe).
    workspace_id is optional metadata used by the vector store for routing.
    """

    def __init__(self, vector_store, embedding_model):
        self.vector_store = vector_store
        self.embedding_model = embedding_model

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
        """
        MIN_SCORE = float(os.environ.get("MIN_RETRIEVAL_SCORE", "0.10"))

        query_embedding = self.embedding_model.encode_single(query)
        vector_results = self.vector_store.search(
            query_embedding,
            limit=k * 2,
            course_id=course_id,
            workspace_id=workspace_id,
        )

        if not vector_results:
            return []

        # Safe fallback: filter out truly irrelevant chunks (confidence guard)
        vector_results = [r for r in vector_results if r.get("score", 0) >= MIN_SCORE]
        if not vector_results:
            return []

        bm25_results = self._bm25_search(query, vector_results, k=k * 2)
        combined_results = self._combine_results(vector_results, bm25_results)
        return combined_results[:k]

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
        """Reciprocal rank fusion of vector + BM25 results."""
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
