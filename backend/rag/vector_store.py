"""
Multi-tenant ChromaDB vector store for ClassroomRAG.

Each course gets its own isolated ChromaDB collection named:
  c_{course_id_with_underscores}

Retrieval is ALWAYS scoped to a specific course collection.
Querying without a course_id returns [] (fail-safe — no global scope leak).

Documents without a course go to the GENERAL_COLLECTION ('general') and
are never returned in course-scoped queries.
"""
from typing import List, Dict, Optional
import chromadb
import uuid
import os
import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

GENERAL_COLLECTION = "general"


def _safe_name(course_id: str) -> str:
    """Return a ChromaDB-safe collection name for a given course_id.

    Format: c_{course_id_with_underscores_instead_of_dashes}  (max 63 chars)
    """
    return ("c_" + course_id.replace("-", "_"))[:63]


class VectorStore:
    """
    Multi-tenant ChromaDB vector store.

    Public interface (unchanged from callers' perspective):
      - create_collection()         — no-op in multi-tenant mode
      - add_chunks(...)             — routes to correct course collection
      - search(...)                 — queries ONLY the specified course collection
      - delete_collection()         — deletes ALL collections (admin reset)
      - get_stats()                 — aggregate stats across all collections

    New multi-tenant helpers:
      - get_or_create_course_collection(course_id, workspace_id)
      - delete_course_collection(course_id)
      - delete_document_chunks(course_id, document_id)
      - get_course_stats(course_id)
    """

    def __init__(
        self,
        persist_directory: str = "./data/chroma",
        collection_name: str = "classroom_rag",  # kept for compat, not used
        embedding_dim: int = 384,
    ):
        os.makedirs(persist_directory, exist_ok=True)
        self._persist_directory = persist_directory
        self.client = chromadb.PersistentClient(path=persist_directory)
        self.embedding_dim = embedding_dim
        # In-process collection cache: safe_name → Collection object
        # NOTE: used for WRITE operations only. READS always use a fresh client
        # to avoid stale state when Celery worker writes in a different process.
        self._cache: Dict[str, object] = {}

    # ── Backward-compat no-op ─────────────────────────────────────────────────

    def create_collection(self):
        """No-op — collections are created on demand per course."""
        pass

    # ── Collection management ─────────────────────────────────────────────────

    def _get_or_create(self, name: str, meta: Optional[Dict] = None):
        """Return cached collection or get/create from ChromaDB."""
        if name in self._cache:
            return self._cache[name]
        try:
            col = self.client.get_collection(name=name)
        except Exception:
            create_meta = {"hnsw:space": "cosine"}
            if meta:
                create_meta.update(meta)
            col = self.client.create_collection(name=name, metadata=create_meta)
        self._cache[name] = col
        return col

    def get_or_create_course_collection(
        self, course_id: str, workspace_id: Optional[str] = None
    ):
        """Get (or create) the per-course ChromaDB collection."""
        name = _safe_name(course_id)
        return self._get_or_create(
            name,
            {
                "course_id": course_id,
                "workspace_id": workspace_id or "",
                "created_at": datetime.now(timezone.utc).isoformat(),
            },
        )

    # ── Writes ────────────────────────────────────────────────────────────────

    def add_chunks(
        self,
        chunks: List[Dict],
        embeddings: List[List[float]],
        course_id: Optional[str] = None,
        workspace_id: Optional[str] = None,
        document_id: Optional[str] = None,
        # Legacy positional compat — ignored
        filters: Optional[Dict] = None,
    ):
        """
        Add chunks + embeddings to the appropriate course collection.
        Falls back to 'general' collection when course_id is absent.
        """
        if course_id:
            col = self.get_or_create_course_collection(course_id, workspace_id)
        else:
            col = self._get_or_create(GENERAL_COLLECTION)

        ids = [str(uuid.uuid4()) for _ in chunks]
        documents = [c["text"] for c in chunks]
        metadatas = []

        for chunk in chunks:
            meta: Dict = {
                "source_type": str(chunk.get("source_type", "")),
                "filename": str(chunk.get("filename", "")),
                "uploaded_by": str(chunk.get("uploaded_by", "")),
                "chunk_index": int(chunk.get("chunk_index", 0)),
                "course_id": course_id or "",
                "workspace_id": workspace_id or "",
            }
            if document_id:
                meta["document_id"] = document_id
            if chunk.get("page_number"):
                meta["page_number"] = int(chunk["page_number"])
            if chunk.get("section"):
                meta["section"] = str(chunk["section"])
            if chunk.get("heading"):
                meta["heading"] = str(chunk["heading"])
            if chunk.get("url"):
                meta["url"] = str(chunk["url"])
            metadatas.append(meta)

        col.add(ids=ids, embeddings=embeddings, documents=documents, metadatas=metadatas)
        logger.info(
            "Added %d chunks to collection '%s' (course=%s, workspace=%s, doc=%s)",
            len(chunks), col.name, course_id, workspace_id, document_id,
        )

    # ── Reads ─────────────────────────────────────────────────────────────────

    def search(
        self,
        query_embedding: List[float],
        limit: int = 8,
        # Multi-tenant parameters
        course_id: Optional[str] = None,
        workspace_id: Optional[str] = None,
        # Legacy metadata filter param — ignored in multi-tenant mode
        filters: Optional[Dict] = None,
    ) -> List[Dict]:
        """
        Search within the specified course collection only.

        Returns [] when no course_id is provided — FAIL-SAFE by design.
        This prevents any cross-tenant or global-scope data leakage.

        Uses a fresh PersistentClient per call to avoid stale in-process
        state when the Celery worker wrote data in a separate process.
        """
        if not course_id:
            logger.debug("search() called without course_id — returning [] (fail-safe)")
            return []

        name = _safe_name(course_id)
        try:
            # Fresh client: always reads current disk state, not cached process state
            fresh_client = chromadb.PersistentClient(path=self._persist_directory)
            col = fresh_client.get_collection(name=name)
            count = col.count()
            if count == 0:
                return []
            n = min(limit, count)
            results = col.query(query_embeddings=[query_embedding], n_results=n)
        except Exception as exc:
            logger.warning("search() failed for course %s: %s", course_id, exc)
            return []

        formatted: List[Dict] = []
        if results["ids"] and results["ids"][0]:
            for i in range(len(results["ids"][0])):
                r: Dict = {
                    "id": results["ids"][0][i],
                    "score": 1.0 - results["distances"][0][i],
                    "text": results["documents"][0][i],
                }
                if results["metadatas"] and results["metadatas"][0]:
                    r.update(results["metadatas"][0][i])
                formatted.append(r)
        return formatted

    # ── Deletes ───────────────────────────────────────────────────────────────

    def delete_collection(self):
        """Delete ALL collections (used by admin reset)."""
        try:
            for col in self.client.list_collections():
                try:
                    self.client.delete_collection(col.name)
                except Exception:
                    pass
        except Exception:
            pass
        self._cache.clear()
        logger.info("All ChromaDB collections deleted (admin reset)")

    def delete_course_collection(self, course_id: str):
        """Delete the entire collection for a specific course."""
        name = _safe_name(course_id)
        try:
            self.client.delete_collection(name)
            self._cache.pop(name, None)
            logger.info("Deleted course collection '%s'", name)
        except Exception:
            pass

    def delete_document_chunks(self, course_id: str, document_id: str):
        """Delete all vector chunks that belong to a specific document."""
        try:
            col = self.get_or_create_course_collection(course_id)
            col.delete(where={"document_id": document_id})
            logger.info(
                "Deleted chunks for document %s from collection %s",
                document_id, _safe_name(course_id),
            )
        except Exception as exc:
            logger.warning("delete_document_chunks failed (doc=%s): %s", document_id, exc)

    # ── Stats ─────────────────────────────────────────────────────────────────

    def get_stats(self) -> Dict:
        """Aggregate stats across all course + general collections."""
        try:
            # Fresh client to see latest collections written by Celery worker
            fresh_client = chromadb.PersistentClient(path=self._persist_directory)
            cols = fresh_client.list_collections()
            total = 0
            n_course = 0
            for col in cols:
                name = col.name
                if name.startswith("c_") or name == GENERAL_COLLECTION:
                    try:
                        total += col.count()
                    except Exception:
                        pass
                    if name.startswith("c_"):
                        n_course += 1
            return {
                "total_points": total,
                "vector_dimension": self.embedding_dim,
                "course_collections": n_course,
            }
        except Exception:
            return {
                "total_points": 0,
                "vector_dimension": self.embedding_dim,
                "course_collections": 0,
            }

    def get_course_stats(self, course_id: str) -> Dict:
        """Stats for a single course collection."""
        try:
            col = self.get_or_create_course_collection(course_id)
            return {
                "course_id": course_id,
                "collection": col.name,
                "chunks": col.count(),
            }
        except Exception:
            return {"course_id": course_id, "chunks": 0}
