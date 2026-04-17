"""
eval/seed_eval_data.py
----------------------
Seeds fixture course materials into ChromaDB + MongoDB for evaluation runs.

This script is idempotent: re-running it will update existing data without
creating duplicates.

What it does:
1. Creates an "Eval: ML Fundamentals" workspace (eval_ml_workspace).
2. Creates an "Eval ML Fundamentals" course + an "Eval History" course.
3. Directly ingests the fixture .txt files (bypasses Celery):
   - ml_fundamentals.txt
   - neural_networks.txt
   - model_evaluation.txt   → ML course
   - history_of_computing.txt → History course
4. Embeds and indexes all chunks into per-course ChromaDB collections.
5. Writes eval/data/manifest.json mapping course_ref → course_id.

Usage:
  cd /app/backend
  python -m eval.seed_eval_data

  # Or via the API:
  POST /api/eval/seed   (requires professor auth)
"""
import json
import logging
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

# Ensure backend root is on sys.path when running as __main__
ROOT_DIR = Path(__file__).parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from dotenv import load_dotenv
load_dotenv(ROOT_DIR / ".env")

logger = logging.getLogger(__name__)

FIXTURES_DIR = Path(__file__).parent / "data" / "fixtures"
MANIFEST_PATH = Path(__file__).parent / "data" / "manifest.json"

EVAL_WORKSPACE_NAME = "Eval Workspace (auto-seeded)"
EVAL_ML_COURSE_NAME = "Eval ML Fundamentals"
EVAL_HISTORY_COURSE_NAME = "Eval History of Computing"

EVAL_ML_COURSE_REF = "eval_ml_fundamentals"
EVAL_HISTORY_COURSE_REF = "eval_history_course"

ML_FIXTURE_FILES = [
    "ml_fundamentals.txt",
    "neural_networks.txt",
    "model_evaluation.txt",
]

HISTORY_FIXTURE_FILES = [
    "history_of_computing.txt",
]


def _get_db():
    """Return a sync pymongo database connection."""
    from pymongo import MongoClient
    client = MongoClient(os.environ["MONGO_URL"])
    db = client[os.environ["DB_NAME"]]
    return client, db


def _get_rag():
    """Initialize RAG components (embedding model + vector store)."""
    from rag.embeddings import create_embedding_model
    from rag.vector_store import VectorStore
    from rag.chunker import create_chunks_with_metadata

    embedding_model = create_embedding_model()
    vector_store = VectorStore(
        persist_directory=os.environ.get("CHROMA_PERSIST_DIR", "./data/chroma"),
        embedding_dim=embedding_model.dimension,
    )
    vector_store.create_collection()
    return embedding_model, vector_store, create_chunks_with_metadata


def _upsert_workspace(db, name: str, owner_email: str) -> str:
    """Get or create an eval workspace. Returns workspace id."""
    existing = db.workspaces.find_one({"name": name}, {"_id": 0, "id": 1})
    if existing:
        logger.info("Workspace already exists: %s → %s", name, existing["id"])
        return existing["id"]
    ws_id = str(uuid.uuid4())
    db.workspaces.insert_one({
        "id": ws_id,
        "name": name,
        "description": "Auto-seeded workspace for evaluation harness.",
        "owner_id": owner_email,
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    logger.info("Created workspace: %s → %s", name, ws_id)
    return ws_id


def _upsert_course(db, name: str, code: str, workspace_id: str, instructor_email: str) -> str:
    """Get or create a course. Returns course id."""
    existing = db.courses.find_one({"name": name}, {"_id": 0, "id": 1})
    if existing:
        logger.info("Course already exists: %s → %s", name, existing["id"])
        return existing["id"]
    course_id = str(uuid.uuid4())
    db.courses.insert_one({
        "id": course_id,
        "name": name,
        "code": code,
        "description": f"Auto-seeded course for evaluation: {name}",
        "workspace_id": workspace_id,
        "instructor_id": instructor_email,
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    logger.info("Created course: %s → %s", name, course_id)
    return course_id


def _ingest_fixture(
    db,
    embedding_model,
    vector_store,
    create_chunks,
    fixture_path: Path,
    course_id: str,
    workspace_id: str,
    instructor_email: str,
):
    """
    Ingest one fixture .txt file into ChromaDB and MongoDB.

    Skips if a document with this filename already exists for this course.
    """
    filename = fixture_path.name

    # Idempotency: skip if already ingested for this course
    existing_doc = db.documents.find_one(
        {"filename": filename, "course_id": course_id}, {"_id": 0, "id": 1}
    )
    if existing_doc:
        logger.info("Already ingested: %s (course=%s) — skipping", filename, course_id)
        return existing_doc["id"]

    text = fixture_path.read_text(encoding="utf-8")

    extracted = [{
        "text": text,
        "source_type": "txt",
        "filename": filename,
        "uploaded_by": instructor_email,
        "chunk_index": 0,
        "total_chunks": 1,
    }]

    chunks = create_chunks(
        extracted,
        chunk_size=int(os.environ.get("CHUNK_SIZE", 800)),
        overlap=int(os.environ.get("CHUNK_OVERLAP", 100)),
    )

    # Embed
    texts = [c["text"] for c in chunks]
    embeddings = embedding_model.encode(texts).tolist()

    doc_id = str(uuid.uuid4())
    for chunk in chunks:
        chunk["uploaded_by"] = instructor_email
        chunk["filename"] = filename
        chunk["source_type"] = "txt"

    # Index into ChromaDB
    vector_store.add_chunks(
        chunks=chunks,
        embeddings=embeddings,
        course_id=course_id,
        workspace_id=workspace_id,
        document_id=doc_id,
    )

    # Store metadata in MongoDB
    db.documents.insert_one({
        "id": doc_id,
        "filename": filename,
        "source_type": "txt",
        "total_chunks": len(chunks),
        "uploaded_by": instructor_email,
        "course_id": course_id,
        "status": "completed",
        "uploaded_at": datetime.now(timezone.utc).isoformat(),
    })

    logger.info(
        "Ingested %s → %d chunks (course=%s, doc=%s)",
        filename, len(chunks), course_id, doc_id,
    )
    return doc_id


def seed(instructor_email: str = "professor@classroom.edu") -> dict:
    """
    Main seeding function. Idempotent — safe to call multiple times.

    Returns
    -------
    dict with keys:
      workspace_id, ml_course_id, history_course_id, manifest, ingested_files
    """
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    client, db = _get_db()
    try:
        embedding_model, vector_store, create_chunks = _get_rag()

        # 1. Workspace
        ws_id = _upsert_workspace(db, EVAL_WORKSPACE_NAME, instructor_email)

        # 2. Courses
        ml_course_id = _upsert_course(
            db, EVAL_ML_COURSE_NAME, "EVAL-ML101", ws_id, instructor_email
        )
        history_course_id = _upsert_course(
            db, EVAL_HISTORY_COURSE_NAME, "EVAL-HIST101", ws_id, instructor_email
        )

        # 3. Ingest fixture files
        ingested: list = []

        for fname in ML_FIXTURE_FILES:
            fpath = FIXTURES_DIR / fname
            if not fpath.exists():
                logger.warning("Fixture file not found: %s — skipping", fpath)
                continue
            doc_id = _ingest_fixture(
                db, embedding_model, vector_store, create_chunks,
                fpath, ml_course_id, ws_id, instructor_email,
            )
            ingested.append({"filename": fname, "course": "eval_ml_fundamentals", "doc_id": doc_id})

        for fname in HISTORY_FIXTURE_FILES:
            fpath = FIXTURES_DIR / fname
            if not fpath.exists():
                logger.warning("Fixture file not found: %s — skipping", fpath)
                continue
            doc_id = _ingest_fixture(
                db, embedding_model, vector_store, create_chunks,
                fpath, history_course_id, ws_id, instructor_email,
            )
            ingested.append({"filename": fname, "course": "eval_history_course", "doc_id": doc_id})

        # 4. Write manifest
        manifest = {
            EVAL_ML_COURSE_REF: ml_course_id,
            EVAL_HISTORY_COURSE_REF: history_course_id,
        }
        MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(MANIFEST_PATH, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)
        logger.info("Manifest written: %s", MANIFEST_PATH)

        return {
            "workspace_id": ws_id,
            "ml_course_id": ml_course_id,
            "history_course_id": history_course_id,
            "manifest": manifest,
            "ingested_files": ingested,
        }
    finally:
        client.close()


if __name__ == "__main__":
    result = seed()
    print("\n✓ Seed complete:")
    print(json.dumps(result, indent=2))
