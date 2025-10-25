import time
import json
from typing import List, Dict, Any, Tuple
from collections import defaultdict

import httpx
from sentence_transformers import SentenceTransformer, CrossEncoder
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams, PointStruct, Filter, FieldCondition, MatchValue
from rank_bm25 import BM25Okapi
from loguru import logger

from settings import settings


class RAGPipeline:
    def __init__(self):
        self.settings = settings
        
        # Initialize models
        logger.info("Loading embedding model...")
        self.embedding_model = SentenceTransformer(settings.embedding_model)
        
        logger.info("Loading reranker model...")
        self.reranker = CrossEncoder(settings.reranker_model)
        
        # Initialize Qdrant client
        self.qdrant_client = QdrantClient(
            host=settings.qdrant_host,
            port=settings.qdrant_port
        )
        
        # Initialize collection
        self._ensure_collection()
        
        # BM25 index (will be rebuilt when needed)
        self.bm25_index = None
        self.bm25_docs = []
        self.bm25_metadata = []

    # ---------------------------
    # Qdrant setup
    # ---------------------------
    def _ensure_collection(self):
        """Ensure Qdrant collection exists."""
        try:
            collections = self.qdrant_client.get_collections()
            collection_names = [col.name for col in collections.collections]
            
            if settings.qdrant_collection_name not in collection_names:
                logger.info(f"Creating collection: {settings.qdrant_collection_name}")
                self.qdrant_client.create_collection(
                    collection_name=settings.qdrant_collection_name,
                    vectors_config=VectorParams(
                        size=384,  # BGE-small embedding dimension
                        distance=Distance.COSINE
                    )
                )
            else:
                logger.info(f"Collection {settings.qdrant_collection_name} already exists")
        except Exception as e:
            logger.error(f"Error ensuring collection: {e}")
            raise

    # ---------------------------
    # Ingestion
    # ---------------------------
    def add_documents(self, chunks: List[Dict[str, Any]]) -> bool:
        """Add document chunks to vector store."""
        if not chunks:
            logger.warning("No chunks to add")
            return False
        
        try:
            texts = [chunk["text"] for chunk in chunks]
            logger.info(f"Generating embeddings for {len(texts)} chunks...")
            embeddings = self.embedding_model.encode(texts, convert_to_tensor=False)
            
            points = []
            for i, (chunk, embedding) in enumerate(zip(chunks, embeddings)):
                point = PointStruct(
                    id=chunk["id"],
                    vector=embedding.tolist(),
                    payload={
                        "text": chunk["text"],
                        "metadata": chunk["metadata"]
                    }
                )
                points.append(point)
            
            logger.info("Upserting points to Qdrant...")
            self.qdrant_client.upsert(
                collection_name=settings.qdrant_collection_name,
                points=points
            )
            
            self._rebuild_bm25_index()
            logger.info(f"Successfully added {len(chunks)} chunks to vector store")
            return True
            
        except Exception as e:
            logger.error(f"Error adding documents: {e}")
            return False

    def _rebuild_bm25_index(self):
        """Rebuild BM25 index from all documents in Qdrant."""
        try:
            logger.info("Rebuilding BM25 index...")
            response = self.qdrant_client.scroll(
                collection_name=settings.qdrant_collection_name,
                limit=10000,
                with_payload=True,
                with_vectors=False
            )
            
            docs = response[0]
            if not docs:
                logger.warning("No documents found for BM25 index")
                return
            
            self.bm25_docs = []
            self.bm25_metadata = []
            
            for doc in docs:
                text = doc.payload.get("text", "")
                tokens = text.lower().split()
                self.bm25_docs.append(tokens)
                self.bm25_metadata.append({
                    "id": doc.id,
                    "text": text,
                    "metadata": doc.payload.get("metadata", {})
                })
            
            self.bm25_index = BM25Okapi(self.bm25_docs)
            logger.info(f"BM25 index rebuilt with {len(self.bm25_docs)} documents")
            
        except Exception as e:
            logger.error(f"Error rebuilding BM25 index: {e}")

    # ---------------------------
    # Hybrid Search
    # ---------------------------
    def hybrid_search(self, query: str, course_tag: str = None) -> List[Dict[str, Any]]:
        """Perform hybrid search combining vector and BM25 search."""
        start_time = time.time()
        
        vector_results = self._vector_search(query, course_tag)
        bm25_results = self._bm25_search(query, course_tag)
        merged_results = self._reciprocal_rank_fusion(vector_results, bm25_results)
        
        search_time = time.time() - start_time
        logger.info(f"Hybrid search completed in {search_time:.3f}s, found {len(merged_results)} results")
        
        return merged_results[:settings.vector_top_k + settings.bm25_top_k]

    def _vector_search(self, query: str, course_tag: str = None) -> List[Dict[str, Any]]:
        """Perform vector similarity search."""
        try:
            query_embedding = self.embedding_model.encode([query])[0]
            query_filter = None
            if course_tag:
                query_filter = Filter(
                    must=[FieldCondition(
                        key="metadata.course_tag",
                        match=MatchValue(value=course_tag)
                    )]
                )
            
            results = self.qdrant_client.search(
                collection_name=settings.qdrant_collection_name,
                query_vector=query_embedding.tolist(),
                query_filter=query_filter,
                limit=settings.vector_top_k,
                with_payload=True,
                score_threshold=0.3
            )
            
            return [{
                "id": result.id,
                "text": result.payload["text"],
                "metadata": result.payload["metadata"],
                "vector_score": result.score,
                "search_type": "vector"
            } for result in results]
            
        except Exception as e:
            logger.error(f"Error in vector search: {e}")
            return []

    def _bm25_search(self, query: str, course_tag: str = None) -> List[Dict[str, Any]]:
        """Perform BM25 search."""
        if not self.bm25_index or not self.bm25_docs:
            logger.warning("BM25 index not available")
            return []
        
        try:
            query_tokens = query.lower().split()
            scores = self.bm25_index.get_scores(query_tokens)
            top_indices = scores.argsort()[::-1][:settings.bm25_top_k]
            
            bm25_results = []
            for idx in top_indices:
                if scores[idx] > 0:
                    doc_metadata = self.bm25_metadata[idx]
                    if course_tag and doc_metadata["metadata"].get("course_tag") != course_tag:
                        continue
                    bm25_results.append({
                        "id": doc_metadata["id"],
                        "text": doc_metadata["text"],
                        "metadata": doc_metadata["metadata"],
                        "bm25_score": float(scores[idx]),
                        "search_type": "bm25"
                    })
            return bm25_results
        except Exception as e:
            logger.error(f"Error in BM25 search: {e}")
            return []

    def _reciprocal_rank_fusion(self, vector_results: List[Dict], bm25_results: List[Dict], k: int = 60) -> List[Dict]:
        """Combine results using Reciprocal Rank Fusion."""
        vector_lookup = {doc["id"]: (rank + 1, doc) for rank, doc in enumerate(vector_results)}
        bm25_lookup = {doc["id"]: (rank + 1, doc) for rank, doc in enumerate(bm25_results)}
        
        rrf_scores = defaultdict(float)
        all_docs = {}
        
        for doc_id, (rank, doc) in vector_lookup.items():
            rrf_scores[doc_id] += 1.0 / (k + rank)
            all_docs[doc_id] = doc
        
        for doc_id, (rank, doc) in bm25_lookup.items():
            rrf_scores[doc_id] += 1.0 / (k + rank)
            if doc_id not in all_docs:
                all_docs[doc_id] = doc
        
        sorted_docs = sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True)
        
        merged_results = []
        for doc_id, rrf_score in sorted_docs:
            doc = all_docs[doc_id]
            doc["rrf_score"] = rrf_score
            merged_results.append(doc)
        
        return merged_results

    # ---------------------------
    # Rerank
    # ---------------------------
    def rerank_documents(self, query: str, documents: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Rerank documents using cross-encoder."""
        if not documents:
            return []
        try:
            start_time = time.time()
            pairs = [(query, doc["text"]) for doc in documents]
            rerank_scores = self.reranker.predict(pairs)
            for doc, score in zip(documents, rerank_scores):
                doc["rerank_score"] = float(score)
            reranked_docs = sorted(documents, key=lambda x: x["rerank_score"], reverse=True)
            logger.info(f"Reranking completed in {time.time() - start_time:.3f}s")
            return reranked_docs[:settings.final_top_k]
        except Exception as e:
            logger.error(f"Error in reranking: {e}")
            return documents[:settings.final_top_k]

    # ---------------------------
    # Ollama Integration
    # ---------------------------
    def _ollama_chat(self, prompt: str, system: str = "You are a helpful assistant.") -> str:
        url = f"{self.settings.ollama_url}/api/chat"
        payload = {
            "model": self.settings.ollama_model,
            "stream": False,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "options": {
                "num_ctx": self.settings.num_ctx,
                "temperature": self.settings.temperature,
                "num_predict": self.settings.max_tokens,
            },
        }
        r = httpx.post(url, json=payload, timeout=180)
        if r.status_code == 404:
            raise RuntimeError(
                f"Ollama returned 404 at {url}. Model '{self.settings.ollama_model}' "
                f"is probably not pulled. Run:\n"
                f"docker exec -it prof_ta_ollama ollama pull {self.settings.ollama_model}"
            )
        r.raise_for_status()
        data = r.json()
        return (data.get("message") or {}).get("content", "").strip()

    def generate_answer(self, query: str, contexts: List[Dict[str, Any]]) -> Tuple[str, bool]:
        """Generate answer using Ollama chat API."""
        if not contexts:
            return ("I don't have any relevant information to answer your question. "
                    "Please make sure the course materials have been uploaded.", False)

        context_text = ""
        for i, doc in enumerate(contexts, 1):
            metadata = doc["metadata"]
            source_info = self._format_citation(metadata)
            context_text += f"[Context {i}] {source_info}\n{doc['text']}\n\n"

        system_prompt = (
            "You are a teaching assistant for a course. Answer ONLY using the provided context.\n"
            "Rules:\n"
            "1) Use ONLY the provided context.\n"
            "2) Always include citations: PDFs [Title p.X], URLs [URL#Section].\n"
            "3) If not in context, say: \"I don't have information about this in the course materials.\""
        )
        user_prompt = f"Context:\n{context_text}\nQuestion: {query}\n\nAnswer (with citations):"

        try:
            answer = self._ollama_chat(user_prompt, system=system_prompt)
            if not answer:
                return ("I apologize, but I couldn't generate an answer. Please try rephrasing your question.", False)
            return answer, True
        except Exception as e:
            logger.error(f"Error generating answer: {e}")
            return ("I'm sorry, but I encountered an error while generating the answer. Please try again.", False)

    # ---------------------------
    # Helper Methods
    # ---------------------------
    def _format_citation(self, metadata: Dict[str, Any]) -> str:
        if metadata.get("source_type") == "pdf":
            title = metadata.get("title", "Unknown PDF")
            page = metadata.get("page_number", "?")
            return f"[{title} p.{page}]"
        elif metadata.get("source_type") == "url":
            domain = metadata.get("domain", "Unknown URL")
            return f"[{domain}]"
        else:
            return "[Unknown Source]"

    # ---------------------------
    # Main query pipeline
    # ---------------------------
    def query(self, question: str, course_tag: str = None) -> Dict[str, Any]:
        start_time = time.time()
        try:
            logger.info(f"Processing query: {question[:100]}...")
            search_results = self.hybrid_search(question, course_tag)
            if not search_results:
                return {
                    "answer": "I don't have any relevant information to answer your question. "
                              "Please make sure the course materials have been uploaded.",
                    "citations": [],
                    "contexts": [],
                    "success": False,
                    "latency": time.time() - start_time
                }

            reranked_docs = self.rerank_documents(question, search_results)
            answer, success = self.generate_answer(question, reranked_docs)

            citations = []
            for doc in reranked_docs:
                metadata = doc["metadata"]
                citation = {
                    "source_type": metadata.get("source_type"),
                    "title": metadata.get("title"),
                    "citation": self._format_citation(metadata)
                }
                if metadata.get("source_type") == "pdf":
                    citation["page"] = metadata.get("page_number")
                elif metadata.get("source_type") == "url":
                    citation["url"] = metadata.get("source_url")
                citations.append(citation)

            contexts = []
            for doc in reranked_docs:
                contexts.append({
                    "text": doc["text"],
                    "metadata": doc["metadata"],
                    "scores": {
                        "rerank_score": doc.get("rerank_score", 0),
                        "rrf_score": doc.get("rrf_score", 0),
                        "vector_score": doc.get("vector_score"),
                        "bm25_score": doc.get("bm25_score")
                    }
                })

            total_time = time.time() - start_time
            doc_ids = [doc["metadata"].get("title", "unknown") for doc in reranked_docs]
            logger.info(f"Query processed in {total_time:.3f}s. Retrieved docs: {doc_ids}")

            return {
                "answer": answer,
                "citations": citations,
                "contexts": contexts,
                "success": success,
                "latency": total_time,
                "debug_info": {
                    "total_search_results": len(search_results),
                    "reranked_results": len(reranked_docs),
                    "doc_ids": doc_ids
                }
            }
        except Exception as e:
            logger.error(f"Error in query pipeline: {e}")
            return {
                "answer": "I encountered an error while processing your question. Please try again.",
                "citations": [],
                "contexts": [],
                "success": False,
                "latency": time.time() - start_time,
                "error": str(e)
            }
