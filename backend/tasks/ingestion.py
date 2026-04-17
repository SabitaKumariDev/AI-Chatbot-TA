"""
Async ingestion task for ClassroomRAG.

Handles the full ingestion pipeline:
  upload / URL fetch  →  parse  →  chunk  →  embed  →  index  →  persist metadata

All progress is tracked in MongoDB ingestion_jobs collection.
Timing data is stored per-stage and exposed via the /api/metrics endpoint.
"""
import os
import sys
import time
import logging
from pathlib import Path
from datetime import datetime, timezone

from pymongo import MongoClient

ROOT_DIR = Path(__file__).parent.parent
# Ensure backend modules are importable
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from dotenv import load_dotenv
load_dotenv(ROOT_DIR / '.env')

from celery_app import celery_app

logger = logging.getLogger(__name__)

# ─── Lazy RAG component initialization ────────────────────────────────────────
# Initialized once per worker process, not per task.
_rag = None


def _get_rag():
    global _rag
    if _rag is None:
        from rag.embeddings import create_embedding_model
        from rag.vector_store import VectorStore
        from rag.chunker import create_chunks_with_metadata

        embedding_model = create_embedding_model()
        vector_store = VectorStore(
            persist_directory=os.environ.get('CHROMA_PERSIST_DIR', './data/chroma'),
            embedding_dim=embedding_model.dimension,
        )
        vector_store.create_collection()
        _rag = {
            'embedding_model': embedding_model,
            'vector_store': vector_store,
            'create_chunks': create_chunks_with_metadata,
        }
    return _rag


# ─── MongoDB helpers (sync pymongo) ───────────────────────────────────────────

def _get_db():
    client = MongoClient(os.environ['MONGO_URL'])
    db = client[os.environ['DB_NAME']]
    return client, db


def _update_job(db, job_id: str, updates: dict):
    updates['updated_at'] = datetime.now(timezone.utc).isoformat()
    db.ingestion_jobs.update_one({'id': job_id}, {'$set': updates})


# ─── Celery task ──────────────────────────────────────────────────────────────

@celery_app.task(
    bind=True,
    name='tasks.ingestion.process_ingestion_job',
    max_retries=3,
    default_retry_delay=30,
    acks_late=True,
)
def process_ingestion_job(self, job_id: str):
    """
    Process an ingestion job end-to-end.

    Stages and progress:
      queued (0) → parsing (15) → chunking (40) → embedding (65) → indexing (85) → completed (100)

    Timing data is stored in the job document under 'stage_times_ms' and 'duration_ms'
    so the /api/metrics endpoint can compute averages across jobs.
    """
    client, db = _get_db()
    job_start = time.time()
    stage_times_ms: dict = {}

    try:
        job = db.ingestion_jobs.find_one({'id': job_id}, {'_id': 0})
        if not job:
            return {'status': 'error', 'message': f'Job {job_id} not found'}

        # For log correlation: read request_id stored at enqueue time
        request_id = job.get('request_id', '')
        input_type = job.get('input_type', 'unknown')
        course_id = job.get('course_id', 'none')

        logger.info(
            "ingestion_start",
            extra={
                "job_id": job_id,
                "request_id": request_id,
                "input_type": input_type,
                "course_id": course_id,
            },
        )

        _update_job(db, job_id, {
            'status': 'processing',
            'current_step': 'parsing',
            'progress': 15,
        })

        # ── 1. Parse ────────────────────────────────────────────────────────
        extracted_data = None
        _stage_start = time.time()

        if job['input_type'] == 'file':
            temp_path = job.get('temp_file_path')
            filename = job.get('filename', '')
            ext = filename.lower().rsplit('.', 1)[-1] if '.' in filename else ''

            with open(temp_path, 'rb') as fh:
                file_bytes = fh.read()

            if ext == 'pdf':
                from ingestion.pdf_parser import extract_text_from_pdf
                extracted_data = extract_text_from_pdf(file_bytes, filename)
            elif ext == 'docx':
                from ingestion.docx_parser import extract_text_from_docx
                extracted_data = extract_text_from_docx(file_bytes, filename)
            elif ext == 'pptx':
                from ingestion.pptx_parser import extract_text_from_pptx
                extracted_data = extract_text_from_pptx(file_bytes, filename)
            elif ext == 'txt':
                from ingestion.txt_parser import extract_text_from_txt
                extracted_data = extract_text_from_txt(file_bytes, filename)
            else:
                raise ValueError(f'Unsupported file type: {ext}')

        elif job['input_type'] == 'url':
            from ingestion.web_parser import extract_text_from_url
            allowed = (
                os.environ.get('ALLOW_CRAWL_DOMAINS', '').split(',')
                if os.environ.get('ALLOW_CRAWL_DOMAINS')
                else None
            )
            extracted_data = extract_text_from_url(job['url'], allowed)
            if not extracted_data:
                raise ValueError(f"No content extracted from URL: {job['url']}")
        else:
            raise ValueError(f"Unknown input_type: {job['input_type']}")

        stage_times_ms['parsing_ms'] = round((time.time() - _stage_start) * 1000, 2)
        logger.info(
            "ingestion_stage_complete",
            extra={"job_id": job_id, "stage": "parsing", "duration_ms": stage_times_ms['parsing_ms']},
        )

        # ── 2. Chunk ─────────────────────────────────────────────────────────
        _update_job(db, job_id, {'current_step': 'chunking', 'progress': 40})
        _stage_start = time.time()

        rag = _get_rag()
        chunk_size = int(os.environ.get('CHUNK_SIZE', 800))
        chunk_overlap = int(os.environ.get('CHUNK_OVERLAP', 100))
        chunks = rag['create_chunks'](extracted_data, chunk_size, chunk_overlap)

        now_iso = datetime.now(timezone.utc).isoformat()
        for chunk in chunks:
            chunk['uploaded_by'] = job.get('user_id')
            chunk['uploaded_at'] = now_iso
            if job.get('course_id'):
                chunk['course_id'] = job['course_id']

        stage_times_ms['chunking_ms'] = round((time.time() - _stage_start) * 1000, 2)
        logger.info(
            "ingestion_stage_complete",
            extra={
                "job_id": job_id, "stage": "chunking",
                "chunks_created": len(chunks),
                "duration_ms": stage_times_ms['chunking_ms'],
            },
        )

        # ── 3. Embed ─────────────────────────────────────────────────────────
        _update_job(db, job_id, {'current_step': 'embedding', 'progress': 65})
        _stage_start = time.time()

        texts = [c['text'] for c in chunks]
        embeddings = rag['embedding_model'].encode(texts)

        stage_times_ms['embedding_ms'] = round((time.time() - _stage_start) * 1000, 2)
        logger.info(
            "ingestion_stage_complete",
            extra={"job_id": job_id, "stage": "embedding", "duration_ms": stage_times_ms['embedding_ms']},
        )

        # ── 4. Index ─────────────────────────────────────────────────────────
        _update_job(db, job_id, {'current_step': 'indexing', 'progress': 85})
        _stage_start = time.time()

        import uuid
        doc_id = str(uuid.uuid4())  # generate before indexing so it's stored in chunk metadata

        rag['vector_store'].add_chunks(
            chunks,
            embeddings.tolist(),
            course_id=job.get('course_id'),
            workspace_id=job.get('workspace_id'),
            document_id=doc_id,
        )

        stage_times_ms['indexing_ms'] = round((time.time() - _stage_start) * 1000, 2)
        logger.info(
            "ingestion_stage_complete",
            extra={"job_id": job_id, "stage": "indexing", "duration_ms": stage_times_ms['indexing_ms']},
        )

        # ── 5. Persist document metadata ─────────────────────────────────────
        source_type = job.get('file_ext') or ('web' if job['input_type'] == 'url' else 'file')
        doc = {
            'id': doc_id,
            'filename': job.get('filename') or job.get('url', ''),
            'source_type': source_type,
            'total_chunks': len(chunks),
            'uploaded_by': job.get('user_id'),
            'course_id': job.get('course_id'),
            'uploaded_at': now_iso,
            'status': 'completed',
        }
        db.documents.insert_one(doc)

        # ── 6. Cleanup temp file ──────────────────────────────────────────────
        if job['input_type'] == 'file' and job.get('temp_file_path'):
            try:
                os.unlink(job['temp_file_path'])
            except OSError:
                pass

        # ── 7. Mark completed (with timing data) ──────────────────────────────
        total_duration_ms = round((time.time() - job_start) * 1000, 2)
        _update_job(db, job_id, {
            'status': 'completed',
            'current_step': 'completed',
            'progress': 100,
            'document_id': doc_id,
            'chunks_created': len(chunks),
            'stage_times_ms': stage_times_ms,
            'duration_ms': total_duration_ms,
        })

        logger.info(
            "ingestion_complete",
            extra={
                "job_id": job_id,
                "request_id": request_id,
                "input_type": input_type,
                "course_id": course_id,
                "chunks_created": len(chunks),
                "total_duration_ms": total_duration_ms,
                "stage_times_ms": stage_times_ms,
            },
        )

        return {'status': 'completed', 'job_id': job_id, 'chunks_created': len(chunks)}

    except Exception as exc:
        error_msg = str(exc)
        retry_count = self.request.retries

        if retry_count >= self.max_retries:
            # Final failure — clean up temp file and mark failed
            job = db.ingestion_jobs.find_one({'id': job_id}, {'_id': 0}) or {}
            if job.get('input_type') == 'file' and job.get('temp_file_path'):
                try:
                    os.unlink(job['temp_file_path'])
                except OSError:
                    pass
            total_duration_ms = round((time.time() - job_start) * 1000, 2)
            _update_job(db, job_id, {
                'status': 'failed',
                'current_step': 'failed',
                'error': error_msg,
                'duration_ms': total_duration_ms,
            })
            logger.error(
                "ingestion_failed",
                extra={
                    "job_id": job_id,
                    "error": error_msg,
                    "retries_exhausted": True,
                    "total_duration_ms": total_duration_ms,
                },
            )
            client.close()
            return {'status': 'failed', 'error': error_msg}

        # Transient failure — mark retrying, then raise to trigger Celery retry
        backoff = 30 * (2 ** retry_count)  # 30s, 60s, 120s
        _update_job(db, job_id, {
            'status': 'retrying',
            'current_step': f'retrying (attempt {retry_count + 1}/{self.max_retries})',
            'error': error_msg,
        })
        logger.warning(
            "ingestion_retrying",
            extra={
                "job_id": job_id,
                "attempt": retry_count + 1,
                "max_retries": self.max_retries,
                "backoff_s": backoff,
                "error": error_msg,
            },
        )
        client.close()
        raise self.retry(exc=exc, countdown=backoff)

    finally:
        try:
            client.close()
        except Exception:
            pass
