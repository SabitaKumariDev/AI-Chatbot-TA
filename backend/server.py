from fastapi import FastAPI, APIRouter, File, UploadFile, Depends, HTTPException, status, Form, BackgroundTasks, Request
from fastapi.responses import JSONResponse, StreamingResponse, Response
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorDatabase
import json
import os
import logging
import uuid
from pathlib import Path
from typing import List, Optional
from datetime import datetime, timezone
import time

# Rate limiting
from rate_limiter import ip_rate_limit, user_rate_limit

# Observability: structured logging + metrics
from observability.logging_config import setup_json_logging
from observability.middleware import RequestTracingMiddleware
from observability.context import get_request_id
from observability.metrics import (
    rag_queries_total,
    rag_retrieval_duration_seconds,
    rag_generation_duration_seconds,
    rag_total_duration_seconds,
    rag_chunks_retrieved,
    rag_fallback_total,
)

# Import models
from models import (
    User, UserCreate, RegisterRequest, UserLogin, Token,
    Document, QueryRequest, QueryResponse,
    QueryLog, UsageStats, Course, Workspace, Conversation, ConversationMessage,
    IngestionJob, Enrollment,
)

# Import auth
from auth import (
    authenticate_user, create_user, create_access_token,
    get_current_user, require_professor, get_user_by_email
)

# Import RAG components
from rag.embeddings import create_embedding_model
from rag.vector_store import VectorStore
from rag.retriever import HybridRetriever
from rag.generator import create_generator

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# MongoDB – connection is lazy; get_db() reads env vars on first request.
from database import get_db, close_db

# Celery task import
from tasks.ingestion import process_ingestion_job

# Upload temp directory
UPLOAD_DIR = Path('/tmp/classrag_uploads')
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# Initialize RAG components
embedding_model = create_embedding_model()
vector_store = VectorStore(
    persist_directory=os.environ.get('CHROMA_PERSIST_DIR', './data/chroma'),
    embedding_dim=embedding_model.dimension,
)
vector_store.create_collection()
retriever = HybridRetriever(vector_store, embedding_model)
generator = create_generator()

# Create the main app
app = FastAPI(title="ClassroomRAG API")

# Create a router with the /api prefix
api_router = APIRouter(prefix="/api")

# Configure structured JSON logging (replaces basicConfig)
setup_json_logging(os.environ.get("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)

# ─── Auth endpoints ────────────────────────────────────────────────────────────
@api_router.post("/auth/register", response_model=Token, dependencies=[Depends(ip_rate_limit("auth"))])
async def register(
    request: RegisterRequest,
    database: AsyncIOMotorDatabase = Depends(get_db),
):
    """
    Register a new user.
    Role defaults to 'student'. Supply a valid professor_code to become a professor.
    """
    try:
        expected_code = os.environ.get("PROFESSOR_CODE", "")
        role = (
            "professor"
            if request.professor_code and expected_code and request.professor_code == expected_code
            else "student"
        )
        user_create = UserCreate(
            email=request.email,
            full_name=request.full_name,
            password=request.password,
            role=role,
        )
        user_obj = await create_user(database, user_create)
        access_token = create_access_token(data={"sub": user_obj.email})
        return Token(access_token=access_token, token_type="bearer", user=user_obj)
    except HTTPException as e:
        raise e
    except Exception as e:
        logger.error(f"Registration error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@api_router.post("/auth/login", response_model=Token, dependencies=[Depends(ip_rate_limit("auth"))])
async def login(credentials: UserLogin, database: AsyncIOMotorDatabase = Depends(get_db)):
    """
    Login user.
    """
    user = await authenticate_user(database, credentials.email, credentials.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password"
        )
    access_token = create_access_token(data={"sub": user.email})
    return Token(access_token=access_token, token_type="bearer", user=user)

@api_router.get("/auth/me", response_model=User)
async def get_me(current_user: User = Depends(get_current_user)):
    """Return the authenticated user's profile."""
    return current_user

# ─── Course access helper ─────────────────────────────────────────────────────

async def _get_course_with_access_check(
    database,
    course_id: str,
    user,
) -> dict:
    """
    Fetch the course document and verify the user may access it.
    - Professors: only courses where instructor_id == user.email
    - Students: only enrolled courses
    Raises 403 if the course doesn't exist or access is denied.
    """
    course = await database.courses.find_one({"id": course_id}, {"_id": 0})
    if not course:
        raise HTTPException(
            status_code=404,
            detail="Course not found",
        )
    
    if user.role == "professor":
        # Professor can only access their own courses
        if course["instructor_id"] != user.email:
            raise HTTPException(
                status_code=403,
                detail="You do not have access to this course",
            )
    elif user.role == "student":
        # Student must be enrolled in the course
        enrollment = await database.enrollments.find_one({
            "student_email": user.email,
            "course_id": course_id
        })
        if not enrollment:
            raise HTTPException(
                status_code=403,
                detail="You are not enrolled in this course",
            )
    
    return course


# Ingestion endpoints
@api_router.post("/ingest/upload", dependencies=[Depends(user_rate_limit("ingest"))])
async def upload_document(
    file: UploadFile = File(...),
    course_id: Optional[str] = Form(None),
    database: AsyncIOMotorDatabase = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Enqueue an async ingestion job for an uploaded file.
    Returns immediately with job_id and status='queued'.
    Only professors can upload documents to courses.
    """
    try:
        filename = file.filename
        file_ext = filename.lower().rsplit('.', 1)[-1] if '.' in filename else ''

        if file_ext not in ('pdf', 'docx', 'pptx', 'txt'):
            raise HTTPException(status_code=400, detail=f"Unsupported file type: {file_ext}")

        # Verify access if course_id is provided
        workspace_id = None
        if course_id:
            # Use the access check helper (enforces professor ownership or student enrollment)
            # But for uploads, we only allow professors
            course_doc = await database.courses.find_one({"id": course_id}, {"_id": 0})
            if not course_doc:
                raise HTTPException(status_code=404, detail="Course not found")
            
            # Only professors can upload to their courses
            if current_user.role == "professor":
                if course_doc["instructor_id"] != current_user.email:
                    raise HTTPException(status_code=403, detail="You can only upload to your own courses")
            else:
                raise HTTPException(status_code=403, detail="Only professors can upload course materials")
            
            workspace_id = course_doc.get("workspace_id")

        # Persist file to disk so Celery worker can read it
        file_content = await file.read()
        job = IngestionJob(
            user_id=current_user.email,
            workspace_id=workspace_id,
            course_id=course_id,
            input_type='file',
            filename=filename,
            file_ext=file_ext,
        )
        temp_path = UPLOAD_DIR / f"{job.id}_{filename}"
        temp_path.write_bytes(file_content)

        # Store temp path + request_id in job record (request_id for Celery log correlation)
        job_dict = job.model_dump()
        job_dict['temp_file_path'] = str(temp_path)
        job_dict['request_id'] = get_request_id()
        await database.ingestion_jobs.insert_one(job_dict)

        # Enqueue Celery task with graceful degradation
        try:
            process_ingestion_job.delay(job.id)
            logger.info("Enqueued ingestion job %s for file %s (user=%s)", job.id, filename, current_user.email)
        except Exception as celery_error:
            logger.warning("Failed to enqueue Celery job %s: %s - job remains queued for manual processing", job.id, str(celery_error))
            # Job is still in database with status 'queued', can be picked up when worker is available
        return {
            "job_id": job.id,
            "status": "queued",
            "filename": filename,
            "message": f"Ingestion of '{filename}' queued — track progress via GET /api/jobs/{job.id}",
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Upload enqueue error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@api_router.post("/ingest/web", dependencies=[Depends(user_rate_limit("ingest"))])
async def ingest_url(
    url: str = Form(...),
    course_id: Optional[str] = Form(None),
    database: AsyncIOMotorDatabase = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Enqueue an async ingestion job for a URL.
    Returns immediately with job_id and status='queued'.
    Only professors can upload documents to courses.
    """
    try:
        # Verify access if course_id is provided
        workspace_id = None
        if course_id:
            course_doc = await database.courses.find_one({"id": course_id}, {"_id": 0})
            if not course_doc:
                raise HTTPException(status_code=404, detail="Course not found")
            
            # Only professors can upload to their courses
            if current_user.role == "professor":
                if course_doc["instructor_id"] != current_user.email:
                    raise HTTPException(status_code=403, detail="You can only upload to your own courses")
            else:
                raise HTTPException(status_code=403, detail="Only professors can upload course materials")
            
            workspace_id = course_doc.get("workspace_id")

        job = IngestionJob(
            user_id=current_user.email,
            workspace_id=workspace_id,
            course_id=course_id,
            input_type='url',
            url=url,
        )
        job_dict = job.model_dump()
        job_dict['request_id'] = get_request_id()
        await database.ingestion_jobs.insert_one(job_dict)

        # Enqueue Celery task with graceful degradation
        try:
            process_ingestion_job.delay(job.id)
            logger.info("Enqueued ingestion job %s for URL %s (user=%s)", job.id, url, current_user.email)
        except Exception as celery_error:
            logger.warning("Failed to enqueue Celery job %s: %s - job remains queued for manual processing", job.id, str(celery_error))
            # Job is still in database with status 'queued', can be picked up when worker is available
        return {
            "job_id": job.id,
            "status": "queued",
            "url": url,
            "message": f"Ingestion of URL queued — track progress via GET /api/jobs/{job.id}",
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Web ingest enqueue error: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ─── Ingestion Job endpoints ──────────────────────────────────────────────────

@api_router.get("/jobs/{job_id}", dependencies=[Depends(user_rate_limit("jobs"))])
async def get_job(
    job_id: str,
    database: AsyncIOMotorDatabase = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Fetch the current status of a single ingestion job."""
    job = await database.ingestion_jobs.find_one(
        {"id": job_id, "user_id": current_user.email}, {"_id": 0}
    )
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    job.pop("temp_file_path", None)  # never expose temp paths
    return job


@api_router.get("/jobs", dependencies=[Depends(user_rate_limit("jobs"))])
async def list_jobs(
    course_id: Optional[str] = None,
    limit: int = 20,
    database: AsyncIOMotorDatabase = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List ingestion jobs for the current user (newest first)."""
    query: dict = {"user_id": current_user.email}
    if course_id:
        query["course_id"] = course_id
    cursor = (
        database.ingestion_jobs
        .find(query, {"_id": 0, "temp_file_path": 0})
        .sort("created_at", -1)
        .limit(limit)
    )
    jobs = await cursor.to_list(length=limit)
    return {"jobs": jobs}


# Query endpoint
@api_router.post("/ask", response_model=QueryResponse, dependencies=[Depends(user_rate_limit("ask"))])
async def ask_question(
    question: str = Form(...),
    k_results: Optional[int] = Form(None),
    course_id: Optional[str] = Form(None),
    conversation_id: Optional[str] = Form(None),
    database: AsyncIOMotorDatabase = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Ask a question and get an answer with citations.
    """
    try:
        start_time = time.time()

        # Verify course access and resolve workspace_id
        workspace_id = None
        if course_id:
            course_doc = await _get_course_with_access_check(database, course_id, current_user)
            workspace_id = course_doc.get("workspace_id")

        # ── Timed retrieval ────────────────────────────────────────────────
        k = k_results or int(os.environ.get('K_RESULTS', 8))
        _retr_start = time.time()
        retrieved_chunks = retriever.retrieve(question, k=k, course_id=course_id, workspace_id=workspace_id)
        retrieval_ms = (time.time() - _retr_start) * 1000

        # ── Timed generation ───────────────────────────────────────────────
        _gen_start = time.time()
        answer, citations, tokens_used = await generator.generate_answer(question, retrieved_chunks)
        gen_ms = (time.time() - _gen_start) * 1000

        total_ms = (time.time() - start_time) * 1000

        # ── Prometheus RAG metrics ─────────────────────────────────────────
        _has_course = bool(course_id)
        _has_results = bool(retrieved_chunks)
        _model = os.environ.get("OPENAI_MODEL", "unknown")
        rag_queries_total.labels(
            has_course=str(_has_course).lower(),
            has_results=str(_has_results).lower(),
            stream="false",
        ).inc()
        rag_retrieval_duration_seconds.labels(has_course=str(_has_course).lower()).observe(retrieval_ms / 1000)
        rag_generation_duration_seconds.labels(model=_model).observe(gen_ms / 1000)
        rag_total_duration_seconds.labels(stream="false").observe(total_ms / 1000)
        rag_chunks_retrieved.observe(len(retrieved_chunks))
        if not retrieved_chunks:
            rag_fallback_total.labels(reason="no_course" if not course_id else "empty_retrieval").inc()

        # ── Structured RAG query log ───────────────────────────────────────
        logger.info(
            "rag_query",
            extra={
                "user_id": current_user.email,
                "course_id": course_id,
                "workspace_id": workspace_id,
                "retrieval_latency_ms": round(retrieval_ms, 2),
                "generation_latency_ms": round(gen_ms, 2),
                "total_latency_ms": round(total_ms, 2),
                "chunks_retrieved": len(retrieved_chunks),
                "model_name": _model,
                "tokens_used": tokens_used,
                "has_results": _has_results,
                "stream": False,
            },
        )
        
        # Persist conversation
        conv_id = await _get_or_create_conversation(
            database, current_user.email, question, conversation_id, course_id
        )
        await _save_messages(database, conv_id, question, answer, [c.model_dump() for c in citations], tokens_used)
        
        # Create response
        response = QueryResponse(
            answer=answer,
            citations=citations,
            sources_used=len(citations),
            conversation_id=conv_id,
        )
        
        # Log query
        query_log = QueryLog(
            question=question,
            answer=answer,
            user_id=current_user.email,
            user_role=current_user.role,
            sources_used=len(citations),
            latency_ms=total_ms,
            token_count=tokens_used if tokens_used > 0 else None,
            found_answer=(answer not in (
                "Not found in provided materials.",
                "No relevant materials found to answer this question.",
                "I was unable to generate a response at this time. Please try again later.",
            ))
        )
        log_dict = query_log.model_dump()
        log_dict['timestamp'] = log_dict['timestamp'].isoformat()
        await database.query_logs.insert_one(log_dict)
        
        return response
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error("ask_error", extra={"error": str(e), "course_id": course_id})
        raise HTTPException(status_code=500, detail=str(e))


# ─── Conversation helpers ──────────────────────────────────────────────────────

async def _get_or_create_conversation(
    database,
    user_id: str,
    question: str,
    conversation_id: Optional[str],
    course_id: Optional[str],
) -> str:
    """Return existing conversation ID or create a new one."""
    if conversation_id:
        conv = await database.conversations.find_one(
            {"id": conversation_id, "user_id": user_id}
        )
        if conv:
            return conversation_id

    new_id = str(uuid.uuid4())
    title = question[:60].strip() + ("..." if len(question) > 60 else "")
    now = datetime.now(timezone.utc).isoformat()
    await database.conversations.insert_one({
        "id": new_id,
        "user_id": user_id,
        "title": title,
        "course_id": course_id,
        "created_at": now,
        "updated_at": now,
        "message_count": 0,
    })
    return new_id


async def _save_messages(
    database,
    conversation_id: str,
    question: str,
    answer: str,
    citations: list,
    tokens_used: int,
):
    """Persist user question + assistant answer as messages, update conversation."""
    now = datetime.now(timezone.utc).isoformat()
    await database.messages.insert_many([
        {
            "id": str(uuid.uuid4()),
            "conversation_id": conversation_id,
            "role": "user",
            "content": question,
            "created_at": now,
        },
        {
            "id": str(uuid.uuid4()),
            "conversation_id": conversation_id,
            "role": "assistant",
            "content": answer,
            "citations": citations,
            "tokens_used": tokens_used if tokens_used > 0 else None,
            "created_at": now,
        },
    ])
    await database.conversations.update_one(
        {"id": conversation_id},
        {"$set": {"updated_at": now}, "$inc": {"message_count": 2}},
    )


@api_router.post("/ask/stream", dependencies=[Depends(user_rate_limit("ask"))])
async def ask_question_stream(
    background_tasks: BackgroundTasks,
    question: str = Form(...),
    k_results: Optional[int] = Form(None),
    course_id: Optional[str] = Form(None),
    conversation_id: Optional[str] = Form(None),
    database: AsyncIOMotorDatabase = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Ask a question and receive a streaming SSE response.
    A conversation record is created (or continued) before streaming starts
    so the conversation_id is available in the terminal done event.

    Events:
      {"delta": "<text>"}
      {"done": true, "citations": [...], "conversation_id": "<id>", ...}
    """
    start_time = time.time()
    k = k_results or int(os.environ.get('K_RESULTS', 8))
    _model = os.environ.get("OPENAI_MODEL", "unknown")

    # Verify course access and resolve workspace_id
    workspace_id = None
    if course_id:
        course_doc = await _get_course_with_access_check(database, course_id, current_user)
        workspace_id = course_doc.get("workspace_id")

    # ── Timed retrieval (recorded before streaming starts) ────────────────
    _retr_start = time.time()
    retrieved_chunks = retriever.retrieve(question, k=k, course_id=course_id, workspace_id=workspace_id)
    retrieval_ms = (time.time() - _retr_start) * 1000

    _has_course = bool(course_id)
    _has_results = bool(retrieved_chunks)

    # Retrieval metrics recorded immediately (generation happens inside stream)
    rag_retrieval_duration_seconds.labels(has_course=str(_has_course).lower()).observe(retrieval_ms / 1000)
    rag_chunks_retrieved.observe(len(retrieved_chunks))
    if not retrieved_chunks:
        rag_fallback_total.labels(reason="no_course" if not course_id else "empty_retrieval").inc()

    # Create/get conversation BEFORE streaming so we can include its ID in done event.
    conv_id = await _get_or_create_conversation(
        database, current_user.email, question, conversation_id, course_id
    )

    stream_log: dict = {"answer": "", "tokens": 0, "citations_data": [], "citations_count": 0}

    async def event_stream():
        async for event in generator.stream_answer(question, retrieved_chunks):
            if "delta" in event:
                stream_log["answer"] += event["delta"]
            if event.get("done"):
                stream_log["tokens"] = event.get("tokens_used", 0)
                stream_log["citations_count"] = event.get("sources_used", 0)
                stream_log["citations_data"] = event.get("citations", [])
                event["conversation_id"] = conv_id   # inject into terminal event
            yield f"data: {json.dumps(event)}\n\n"

    async def _persist():
        """Background task: save messages + query log + metrics after stream."""
        try:
            await _save_messages(
                database, conv_id, question,
                stream_log["answer"], stream_log["citations_data"], stream_log["tokens"]
            )
        except Exception as exc:
            logger.warning("message_save_failed", extra={"error": str(exc)})
        try:
            total_ms = (time.time() - start_time) * 1000
            gen_ms = total_ms - retrieval_ms

            # Prometheus metrics (generation + total)
            rag_queries_total.labels(
                has_course=str(_has_course).lower(),
                has_results=str(_has_results).lower(),
                stream="true",
            ).inc()
            rag_generation_duration_seconds.labels(model=_model).observe(gen_ms / 1000)
            rag_total_duration_seconds.labels(stream="true").observe(total_ms / 1000)

            # Structured log
            logger.info(
                "rag_query",
                extra={
                    "user_id": current_user.email,
                    "course_id": course_id,
                    "workspace_id": workspace_id,
                    "retrieval_latency_ms": round(retrieval_ms, 2),
                    "generation_latency_ms": round(gen_ms, 2),
                    "total_latency_ms": round(total_ms, 2),
                    "chunks_retrieved": len(retrieved_chunks),
                    "model_name": _model,
                    "tokens_used": stream_log["tokens"],
                    "has_results": _has_results,
                    "stream": True,
                },
            )

            query_log = QueryLog(
                question=question,
                answer=stream_log["answer"],
                user_id=current_user.email,
                user_role=current_user.role,
                sources_used=stream_log["citations_count"],
                latency_ms=total_ms,
                token_count=stream_log["tokens"] if stream_log["tokens"] > 0 else None,
                found_answer=bool(stream_log["answer"].strip()),
            )
            log_dict = query_log.model_dump()
            log_dict["timestamp"] = log_dict["timestamp"].isoformat()
            await database.query_logs.insert_one(log_dict)
        except Exception as exc:
            logger.warning("query_log_failed", extra={"error": str(exc)})

    background_tasks.add_task(_persist)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

# ─── Workspace endpoints ──────────────────────────────────────────────────────

@api_router.post("/workspaces")
async def create_workspace(
    name: str = Form(...),
    description: str = Form(""),
    database: AsyncIOMotorDatabase = Depends(get_db),
    current_user: User = Depends(require_professor),
):
    ws = {
        "id": str(uuid.uuid4()),
        "name": name,
        "description": description,
        "owner_id": current_user.email,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await database.workspaces.insert_one(ws)
    ws.pop("_id", None)
    return ws


@api_router.get("/workspaces")
async def list_workspaces(
    database: AsyncIOMotorDatabase = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = {"owner_id": current_user.email} if current_user.role == "professor" else {}
    cursor = database.workspaces.find(query, {"_id": 0}).sort("created_at", -1)
    workspaces = await cursor.to_list(length=50)
    return {"workspaces": workspaces}


# ─── Course endpoints ──────────────────────────────────────────────────────────

@api_router.post("/courses")
async def create_course(
    name: str = Form(...),
    code: str = Form(...),
    description: str = Form(""),
    workspace_id: Optional[str] = Form(None),
    database: AsyncIOMotorDatabase = Depends(get_db),
    current_user: User = Depends(require_professor),
):
    course = {
        "id": str(uuid.uuid4()),
        "name": name,
        "code": code,
        "description": description,
        "workspace_id": workspace_id,
        "instructor_id": current_user.email,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await database.courses.insert_one(course)
    course.pop("_id", None)
    return course


@api_router.get("/courses")
async def list_courses(
    database: AsyncIOMotorDatabase = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Professors see their own courses; students see only enrolled courses."""
    if current_user.role == "professor":
        query = {"instructor_id": current_user.email}
        cursor = database.courses.find(query, {"_id": 0}).sort("created_at", -1)
        courses = await cursor.to_list(length=100)
    else:
        # Students: fetch enrollments first, then get courses
        enrollments = await database.enrollments.find(
            {"student_email": current_user.email}, {"_id": 0, "course_id": 1}
        ).to_list(length=100)
        course_ids = [e["course_id"] for e in enrollments]
        if course_ids:
            cursor = database.courses.find({"id": {"$in": course_ids}}, {"_id": 0}).sort("created_at", -1)
            courses = await cursor.to_list(length=100)
        else:
            courses = []
    
    return {"courses": courses}


@api_router.delete("/courses/{course_id}")
async def delete_course(
    course_id: str,
    database: AsyncIOMotorDatabase = Depends(get_db),
    current_user: User = Depends(require_professor),
):
    result = await database.courses.delete_one(
        {"id": course_id, "instructor_id": current_user.email}
    )
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Course not found or not authorized")
    
    # Also delete all enrollments for this course
    await database.enrollments.delete_many({"course_id": course_id})
    
    return {"message": "Course deleted"}


# ─── Enrollment endpoints ──────────────────────────────────────────────────────

@api_router.post("/courses/{course_id}/enroll")
async def enroll_student(
    course_id: str,
    student_email: str = Form(...),
    database: AsyncIOMotorDatabase = Depends(get_db),
    current_user: User = Depends(require_professor),
):
    """Enroll a student in a course (professor only)."""
    # Verify the professor owns this course
    course = await database.courses.find_one(
        {"id": course_id, "instructor_id": current_user.email}, {"_id": 0}
    )
    if not course:
        raise HTTPException(status_code=404, detail="Course not found or you are not the instructor")
    
    # Verify the student exists and is actually a student
    student = await database.users.find_one({"email": student_email}, {"_id": 0})
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")
    if student["role"] != "student":
        raise HTTPException(status_code=400, detail="User is not a student")
    
    # Check if already enrolled
    existing = await database.enrollments.find_one({
        "student_email": student_email,
        "course_id": course_id
    })
    if existing:
        raise HTTPException(status_code=400, detail="Student already enrolled in this course")
    
    # Create enrollment
    enrollment = Enrollment(
        student_email=student_email,
        course_id=course_id,
        enrolled_by=current_user.email,
    )
    await database.enrollments.insert_one(enrollment.model_dump())
    
    logger.info("Student %s enrolled in course %s by %s", student_email, course_id, current_user.email)
    return {"message": f"Student {student_email} enrolled successfully", "enrollment": enrollment.model_dump()}


@api_router.delete("/courses/{course_id}/enroll/{student_email}")
async def unenroll_student(
    course_id: str,
    student_email: str,
    database: AsyncIOMotorDatabase = Depends(get_db),
    current_user: User = Depends(require_professor),
):
    """Remove a student from a course (professor only)."""
    # Verify the professor owns this course
    course = await database.courses.find_one(
        {"id": course_id, "instructor_id": current_user.email}, {"_id": 0}
    )
    if not course:
        raise HTTPException(status_code=404, detail="Course not found or you are not the instructor")
    
    # Delete enrollment
    result = await database.enrollments.delete_one({
        "student_email": student_email,
        "course_id": course_id
    })
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Enrollment not found")
    
    logger.info("Student %s removed from course %s by %s", student_email, course_id, current_user.email)
    return {"message": f"Student {student_email} removed from course"}


@api_router.get("/courses/{course_id}/students")
async def list_course_students(
    course_id: str,
    database: AsyncIOMotorDatabase = Depends(get_db),
    current_user: User = Depends(require_professor),
):
    """List all students enrolled in a course (professor only)."""
    # Verify the professor owns this course
    course = await database.courses.find_one(
        {"id": course_id, "instructor_id": current_user.email}, {"_id": 0}
    )
    if not course:
        raise HTTPException(status_code=404, detail="Course not found or you are not the instructor")
    
    # Get all enrollments
    enrollments = await database.enrollments.find(
        {"course_id": course_id}, {"_id": 0}
    ).to_list(length=500)
    
    # Enrich with student details
    students_data = []
    for enrollment in enrollments:
        student = await database.users.find_one(
            {"email": enrollment["student_email"]}, 
            {"_id": 0, "email": 1, "full_name": 1}
        )
        if student:
            students_data.append({
                "email": student["email"],
                "full_name": student["full_name"],
                "enrolled_at": enrollment["enrolled_at"],
                "enrolled_by": enrollment.get("enrolled_by"),
            })
    
    return {"course": course, "students": students_data, "total": len(students_data)}


@api_router.get("/students")
async def list_all_students(
    database: AsyncIOMotorDatabase = Depends(get_db),
    current_user: User = Depends(require_professor),
):
    """List all students in the system (professor only) - for enrollment UI."""
    cursor = database.users.find(
        {"role": "student"}, 
        {"_id": 0, "email": 1, "full_name": 1, "created_at": 1}
    ).sort("full_name", 1)
    students = await cursor.to_list(length=500)
    return {"students": students}


# ─── Conversation endpoints ────────────────────────────────────────────────────

@api_router.get("/conversations")
async def list_conversations(
    database: AsyncIOMotorDatabase = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    cursor = (
        database.conversations
        .find({"user_id": current_user.email}, {"_id": 0})
        .sort("updated_at", -1)
        .limit(50)
    )
    conversations = await cursor.to_list(length=50)
    return {"conversations": conversations}


@api_router.get("/conversations/{conversation_id}/messages")
async def get_conversation_messages(
    conversation_id: str,
    database: AsyncIOMotorDatabase = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    conv = await database.conversations.find_one(
        {"id": conversation_id, "user_id": current_user.email}, {"_id": 0}
    )
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    cursor = (
        database.messages
        .find({"conversation_id": conversation_id}, {"_id": 0})
        .sort("created_at", 1)
    )
    messages = await cursor.to_list(length=1000)
    return {"conversation": conv, "messages": messages}


@api_router.delete("/conversations/{conversation_id}")
async def delete_conversation(
    conversation_id: str,
    database: AsyncIOMotorDatabase = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    conv = await database.conversations.find_one(
        {"id": conversation_id, "user_id": current_user.email}
    )
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    await database.messages.delete_many({"conversation_id": conversation_id})
    await database.conversations.delete_one({"id": conversation_id})
    return {"message": "Conversation deleted"}


# Admin endpoints
@api_router.post("/admin/reset")
async def reset_database(
    database: AsyncIOMotorDatabase = Depends(get_db),
    current_user: User = Depends(require_professor),
):
    """Reset the entire knowledge base (professor only)."""
    try:
        vector_store.delete_collection()
        vector_store.create_collection()
        await database.documents.delete_many({})
        logger.info("Database reset by %s", current_user.email)
        return {"message": "Knowledge base reset successfully"}
    except Exception as e:
        logger.error(f"Reset error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@api_router.get("/admin/stats", response_model=UsageStats)
async def get_stats(
    database: AsyncIOMotorDatabase = Depends(get_db),
    current_user: User = Depends(require_professor),
):
    """
    Get usage statistics.
    """
    try:
        # Get query logs
        logs = await database.query_logs.find({}, {"_id": 0}).to_list(10000)
        
        # Calculate stats
        total_queries = len(logs)
        
        # Queries today
        today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        queries_today = sum(1 for log in logs if datetime.fromisoformat(log['timestamp']).replace(tzinfo=timezone.utc) >= today_start)
        
        # Average latency
        avg_latency = sum(log['latency_ms'] for log in logs) / total_queries if total_queries > 0 else 0
        
        # Not found rate
        not_found_count = sum(1 for log in logs if not log['found_answer'])
        not_found_rate = (not_found_count / total_queries * 100) if total_queries > 0 else 0
        
        # Top sources (placeholder)
        top_sources = []
        
        # Queries by day (placeholder)
        queries_by_day = []
        
        stats = UsageStats(
            total_queries=total_queries,
            queries_today=queries_today,
            avg_latency_ms=round(avg_latency, 2),
            not_found_rate=round(not_found_rate, 2),
            top_sources=top_sources,
            queries_by_day=queries_by_day
        )
        
        return stats
        
    except Exception as e:
        logger.error(f"Stats error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@api_router.get("/admin/documents")
async def list_documents(
    database: AsyncIOMotorDatabase = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    List all uploaded documents.
    """
    try:
        documents = await database.documents.find({}, {"_id": 0}).to_list(1000)
        return {"documents": documents}
    except Exception as e:
        logger.error(f"List documents error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@api_router.delete("/admin/documents/{document_id}")
async def delete_document(
    document_id: str,
    database: AsyncIOMotorDatabase = Depends(get_db),
    current_user: User = Depends(require_professor),
):
    """
    Delete a document and its chunks from the knowledge base.
    """
    try:
        # Get document info
        document = await database.documents.find_one({"id": document_id})
        if not document:
            raise HTTPException(status_code=404, detail="Document not found")
        
        # Delete from MongoDB
        result = await database.documents.delete_one({"id": document_id})
        
        if result.deleted_count == 0:
            raise HTTPException(status_code=404, detail="Document not found")
        
        # Delete chunks from the course's ChromaDB collection (if document has a course and document_id)
        if document.get("course_id"):
            vector_store.delete_document_chunks(document["course_id"], document_id)
        
        logger.info("Document %s deleted by %s", document_id, current_user.email)
        return {
            "message": f"Document '{document.get('filename', document_id)}' deleted successfully",
            "document_id": document_id
        }
        
    except HTTPException as e:
        raise e
    except Exception as e:
        logger.error(f"Delete document error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@api_router.get("/health")
async def health_check(database: AsyncIOMotorDatabase = Depends(get_db)):
    """Basic health check endpoint - returns 200 if service is up."""
    try:
        vector_stats = vector_store.get_stats()
        await database.command('ping')
        return {"status": "healthy", "vector_store": vector_stats, "database": "connected"}
    except Exception as e:
        return {"status": "unhealthy", "error": str(e)}

@api_router.get("/health/ready")
async def readiness_check(database: AsyncIOMotorDatabase = Depends(get_db)):
    """
    Comprehensive readiness check - validates all critical dependencies.
    Returns 200 only if all services are ready to accept traffic.
    """
    health_status = {
        "status": "ready",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "checks": {}
    }
    all_healthy = True
    
    # Check MongoDB
    try:
        await database.command('ping')
        health_status["checks"]["mongodb"] = {"status": "healthy", "message": "Connected"}
    except Exception as e:
        health_status["checks"]["mongodb"] = {"status": "unhealthy", "error": str(e)}
        all_healthy = False
    
    # Check Redis
    try:
        import redis
        redis_client = redis.from_url(os.environ.get('REDIS_URL', 'redis://localhost:6379/0'))
        redis_client.ping()
        redis_client.close()
        health_status["checks"]["redis"] = {"status": "healthy", "message": "Connected"}
    except Exception as e:
        health_status["checks"]["redis"] = {"status": "unhealthy", "error": str(e)}
        all_healthy = False
    
    # Check Vector Store
    try:
        vector_stats = vector_store.get_stats()
        health_status["checks"]["vector_store"] = {
            "status": "healthy",
            "stats": vector_stats
        }
    except Exception as e:
        health_status["checks"]["vector_store"] = {"status": "unhealthy", "error": str(e)}
        all_healthy = False
    
    # Check Celery (optional - won't fail readiness if Celery is down)
    try:
        from celery_app import celery_app
        inspect = celery_app.control.inspect(timeout=2.0)
        active_workers = inspect.active()
        if active_workers:
            health_status["checks"]["celery"] = {
                "status": "healthy",
                "workers": list(active_workers.keys())
            }
        else:
            health_status["checks"]["celery"] = {
                "status": "degraded",
                "message": "No active workers (async ingestion unavailable)"
            }
    except Exception as e:
        health_status["checks"]["celery"] = {
            "status": "degraded",
            "error": str(e),
            "message": "Celery unavailable (async ingestion will fail)"
        }
    
    if not all_healthy:
        health_status["status"] = "unhealthy"
        return JSONResponse(status_code=503, content=health_status)
    
    return health_status

@api_router.get("/health/live")
async def liveness_check():
    """
    Liveness check - minimal check that service is running.
    Used by container orchestrators to detect if service needs restart.
    """
    return {
        "status": "alive",
        "timestamp": datetime.now(timezone.utc).isoformat()
    }


# ─── Prometheus Metrics endpoint ──────────────────────────────────────────────

async def _build_mongo_metrics(database: AsyncIOMotorDatabase) -> str:
    """
    Query MongoDB for job/document statistics and format as Prometheus text.

    Called at scrape time (~15-60s intervals).  Results include:
      - ingestion job counts by status + input_type
      - average completed job duration (when timing data is available)
      - document counts per course
      - total query log count + not-found count
    """
    lines: list[str] = []
    try:
        # ── Ingestion job counts ───────────────────────────────────────────
        pipeline = [
            {"$group": {
                "_id": {"status": "$status", "input_type": "$input_type"},
                "count": {"$sum": 1},
            }}
        ]
        job_stats = await database.ingestion_jobs.aggregate(pipeline).to_list(100)
        lines.append("# HELP classrag_ingestion_jobs_total Ingestion jobs by status and input_type")
        lines.append("# TYPE classrag_ingestion_jobs_total gauge")
        for s in job_stats:
            st = s["_id"].get("status", "unknown")
            it = s["_id"].get("input_type", "unknown")
            lines.append(f'classrag_ingestion_jobs_total{{status="{st}",input_type="{it}"}} {s["count"]}')

        # ── Average job duration (completed jobs with timing data) ─────────
        dur_pipeline = [
            {"$match": {"status": "completed", "duration_ms": {"$exists": True, "$gt": 0}}},
            {"$group": {
                "_id": "$input_type",
                "avg_duration_ms": {"$avg": "$duration_ms"},
                "p95_approx": {"$max": "$duration_ms"},
            }}
        ]
        dur_stats = await database.ingestion_jobs.aggregate(dur_pipeline).to_list(20)
        if dur_stats:
            lines.append("# HELP classrag_ingestion_job_avg_duration_ms Average ingestion job duration in ms")
            lines.append("# TYPE classrag_ingestion_job_avg_duration_ms gauge")
            for s in dur_stats:
                it = s["_id"] or "unknown"
                lines.append(
                    f'classrag_ingestion_job_avg_duration_ms{{input_type="{it}"}} {round(s["avg_duration_ms"], 2)}'
                )

        # ── Document counts per course ─────────────────────────────────────
        doc_pipeline = [{"$group": {"_id": "$course_id", "count": {"$sum": 1}}}]
        doc_stats = await database.documents.aggregate(doc_pipeline).to_list(200)
        lines.append("# HELP classrag_documents_per_course Number of documents per course")
        lines.append("# TYPE classrag_documents_per_course gauge")
        for s in doc_stats:
            cid = s["_id"] or "no_course"
            lines.append(f'classrag_documents_per_course{{course_id="{cid}"}} {s["count"]}')

        # ── Query log stats ────────────────────────────────────────────────
        total_q = await database.query_logs.count_documents({})
        not_found_q = await database.query_logs.count_documents({"found_answer": False})
        lines.append("# HELP classrag_query_logs_total Total queries logged in MongoDB")
        lines.append("# TYPE classrag_query_logs_total gauge")
        lines.append(f"classrag_query_logs_total {total_q}")
        lines.append("# HELP classrag_query_not_found_total Queries where retrieval found no answer")
        lines.append("# TYPE classrag_query_not_found_total gauge")
        lines.append(f"classrag_query_not_found_total {not_found_q}")

    except Exception as exc:
        logger.warning("metrics_mongo_query_failed", extra={"error": str(exc)})
        lines.append("# classrag MongoDB metrics temporarily unavailable")

    return "\n".join(lines) + "\n"


@api_router.get("/metrics")
async def prometheus_metrics(database: AsyncIOMotorDatabase = Depends(get_db)):
    """
    Prometheus-compatible metrics scrape endpoint.

    Returns in-process metrics (HTTP, rate-limits, RAG latency) plus
    MongoDB-derived metrics (ingestion job counts/durations, document counts).

    Scrape config example::

        scrape_configs:
          - job_name: classrag
            static_configs:
              - targets: ['<your-backend-host>/api/metrics']
            metrics_path: /api/metrics
    """
    from prometheus_client import generate_latest, CONTENT_TYPE_LATEST

    in_process = generate_latest().decode("utf-8")
    mongo_section = await _build_mongo_metrics(database)

    return Response(
        content=in_process + "\n" + mongo_section,
        media_type=CONTENT_TYPE_LATEST,
    )

# Evaluation harness router
from routes.eval_routes import router as eval_router
api_router.include_router(eval_router)

# Include the router in the main app
app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
)

# Request tracing middleware — outermost layer (added last, runs first)
# Assigns X-Request-ID, records HTTP metrics, emits structured access logs.
app.add_middleware(RequestTracingMiddleware)

@app.on_event("shutdown")
async def shutdown_db_client():
    await close_db()
