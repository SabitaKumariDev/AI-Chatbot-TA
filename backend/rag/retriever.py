from typing import List, Dict, Optional
import re
from collections import Counter
import math

class HybridRetriever:
    """
    Hybrid retrieval combining vector similarity and BM25 keyword search.
    Supports optional course_id filtering to restrict retrieval to a course.
    """
    
    def __init__(self, vector_store, embedding_model):
        self.vector_store = vector_store
        self.embedding_model = embedding_model
    
    def retrieve(self, query: str, k: int = 8, course_id: Optional[str] = None) -> List[Dict]:
        """
        Retrieve relevant chunks using hybrid approach.
        Pass course_id to restrict results to a specific course.
        """
        query_embedding = self.embedding_model.encode_single(query)
        filters = {"course_id": course_id} if course_id else None
        vector_results = self.vector_store.search(query_embedding, limit=k * 2, filters=filters)
        
        bm25_results = self._bm25_search(query, vector_results, k=k * 2)
        combined_results = self._combine_results(vector_results, bm25_results)
        return combined_results[:k]
    
    def _bm25_search(self, query: str, candidates: List[Dict], k: int = 8) -> List[Dict]:
        """
        Simple BM25 scoring on candidate documents.
        """
        query_terms = self._tokenize(query.lower())
        
        scored_docs = []
        for doc in candidates:
            score = self._bm25_score(query_terms, doc['text'].lower())
            scored_docs.append({
                **doc,
                'bm25_score': score
            })
        
        # Sort by BM25 score
        scored_docs.sort(key=lambda x: x['bm25_score'], reverse=True)
        return scored_docs[:k]
    
    def _tokenize(self, text: str) -> List[str]:
        """
        Simple tokenization.
        """
        return re.findall(r'\b\w+\b', text)
    
    def _bm25_score(self, query_terms: List[str], doc_text: str, k1: float = 1.5, b: float = 0.75) -> float:
        """
        Calculate BM25 score.
        Simplified implementation.
        """
        doc_terms = self._tokenize(doc_text)
        doc_length = len(doc_terms)
        avg_doc_length = 500  # Approximate
        
        term_freqs = Counter(doc_terms)
        score = 0.0
        
        for term in query_terms:
            tf = term_freqs.get(term, 0)
            if tf > 0:
                idf = math.log((1000 + 1) / (1 + 1))  # Simplified IDF
                numerator = tf * (k1 + 1)
                denominator = tf + k1 * (1 - b + b * (doc_length / avg_doc_length))
                score += idf * (numerator / denominator)
        
        return score
    
    def _combine_results(self, vector_results: List[Dict], bm25_results: List[Dict]) -> List[Dict]:
        """
        Combine vector and BM25 results with reciprocal rank fusion.
        """
        # Create rank maps
        vector_ranks = {doc['id']: idx for idx, doc in enumerate(vector_results)}
        bm25_ranks = {doc['id']: idx for idx, doc in enumerate(bm25_results)}
        
        # Combine scores
        combined = {}
        all_ids = set(vector_ranks.keys()) | set(bm25_ranks.keys())
        
        for doc_id in all_ids:
            vector_rank = vector_ranks.get(doc_id, len(vector_results))
            bm25_rank = bm25_ranks.get(doc_id, len(bm25_results))
            
            # Reciprocal rank fusion
            rrf_score = (1 / (60 + vector_rank)) + (1 / (60 + bm25_rank))
            
            # Get document data
            doc_data = None
            for doc in vector_results + bm25_results:
                if doc['id'] == doc_id:
                    doc_data = doc
                    break
            
            if doc_data:
                combined[doc_id] = {
                    **doc_data,
                    'rrf_score': rrf_score
                }
        
        # Sort by RRF score
        sorted_results = sorted(combined.values(), key=lambda x: x['rrf_score'], reverse=True)
        return sorted_results
