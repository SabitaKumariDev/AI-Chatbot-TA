"""
Query expansion for improved retrieval recall.

Generates multiple query variations to capture different phrasings
and perspectives of the user's question.
"""
import os
import logging
from typing import List

logger = logging.getLogger(__name__)


class QueryExpander:
    """
    Expands queries into multiple variations for better recall.
    
    Strategies:
    - Synonym replacement (future: using WordNet or embeddings)
    - Question reformulation (future: using LLM)
    - Keyword extraction (current: simple heuristics)
    """
    
    def __init__(self):
        self.max_expansions = int(os.environ.get("QUERY_EXPANSION_COUNT", "2"))
    
    def expand(self, query: str) -> List[str]:
        """
        Generate query variations.
        
        Args:
            query: Original user query
        
        Returns:
            List of query variations (includes original)
        """
        queries = [query]
        
        try:
            # Strategy 1: Add keyword-focused variant
            keyword_query = self._extract_keywords(query)
            if keyword_query and keyword_query != query:
                queries.append(keyword_query)
            
            # Strategy 2: Add question reformulation
            if "?" in query:
                declarative = self._question_to_statement(query)
                if declarative and declarative != query:
                    queries.append(declarative)
            
            # Limit to max_expansions + original
            queries = queries[:self.max_expansions + 1]
            
            if len(queries) > 1:
                logger.debug(
                    "Expanded query into %d variants: %s",
                    len(queries),
                    queries[:2]  # Log first 2
                )
            
            return queries
            
        except Exception as e:
            logger.warning("Query expansion failed: %s", e)
            return [query]
    
    def _extract_keywords(self, query: str) -> str:
        """
        Extract important keywords from query.
        
        Simple heuristic: remove question words and common stopwords.
        """
        stopwords = {
            "what", "is", "are", "the", "a", "an", "how", "why",
            "when", "where", "who", "which", "can", "you", "explain",
            "tell", "me", "about", "describe", "define"
        }
        
        words = query.lower().replace("?", "").split()
        keywords = [w for w in words if w not in stopwords and len(w) > 2]
        
        if not keywords:
            return query
        
        return " ".join(keywords)
    
    def _question_to_statement(self, query: str) -> str:
        """
        Convert question to declarative statement.
        
        Example: "What is machine learning?" → "machine learning"
        """
        query = query.strip().rstrip("?")
        
        # Remove question words at start
        question_starters = [
            "what is", "what are", "how does", "why does",
            "when is", "where is", "who is", "which is",
            "explain", "describe", "define"
        ]
        
        query_lower = query.lower()
        for starter in question_starters:
            if query_lower.startswith(starter):
                # Remove starter and return rest
                remaining = query[len(starter):].strip()
                if remaining:
                    return remaining
        
        return query
