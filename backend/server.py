from fastapi import FastAPI, APIRouter, File, UploadFile, Depends, HTTPException, status, Form, BackgroundTasks
from fastapi.responses import JSONResponse, StreamingResponse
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

# Import models
from models import (
    User, UserCreate, RegisterRequest, UserLogin, Token,
    Document, QueryRequest, QueryResponse,
    QueryLog, UsageStats, Course, Workspace, Conversation, ConversationMessage
)

# Import auth
from auth import (
    authenticate_user, create_user, create_access_token,
    get_current_user, require_professor, get_user_by_email
)

# Import parsers
from ingestion.pdf_parser import extract_text_from_pdf
from ingestion.docx_parser import extract_text_from_docx
from ingestion.pptx_parser import extract_text_from_pptx
from ingestion.txt_parser import extract_text_from_txt
from ingestion.web_parser import extract_text_from_url

# Import RAG components
from rag.embeddings import create_embedding_model
from rag.vector_store import VectorStore
from rag.chunker import create_chunks_with_metadata
from rag.retriever import HybridRetriever
from rag.generator import create_generator

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# MongoDB – connection is lazy; get_db() reads env vars on first request.
from database import get_db, close_db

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

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# ─── Auth endpoints ────────────────────────────────────────────────────────────
@api_router.post("/auth/register", response_model=Token)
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

@api_router.post("/auth/login", response_model=Token)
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

# Ingestion endpoints
@api_router.post("/ingest/upload")
async def upload_document(
    file: UploadFile = File(...),
    course_id: Optional[str] = Form(None),
    database: AsyncIOMotorDatabase = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Upload and process a document.
    """
    try:
        start_time = time.time()
        
        # Read file content
        file_content = await file.read()
        filename = file.filename
        
        # Determine file type and parse
        file_ext = filename.lower().split('.')[-1]
        
        if file_ext == 'pdf':
            extracted_data = extract_text_from_pdf(file_content, filename)
        elif file_ext == 'docx':
            extracted_data = extract_text_from_docx(file_content, filename)
        elif file_ext == 'pptx':
            extracted_data = extract_text_from_pptx(file_content, filename)
        elif file_ext == 'txt':
            extracted_data = extract_text_from_txt(file_content, filename)
        else:
            raise HTTPException(status_code=400, detail=f"Unsupported file type: {file_ext}")
        
        # Create chunks
        chunk_size = int(os.environ.get('CHUNK_SIZE', 800))
        chunk_overlap = int(os.environ.get('CHUNK_OVERLAP', 100))
        chunks = create_chunks_with_metadata(extracted_data, chunk_size, chunk_overlap)
        
        # Generate embeddings
        chunk_texts = [chunk['text'] for chunk in chunks]
        embeddings = embedding_model.encode(chunk_texts)
        
        # Add metadata
        for chunk in chunks:
            chunk['uploaded_by'] = current_user.email
            chunk['uploaded_at'] = datetime.now(timezone.utc).isoformat()
            if course_id:
                chunk['course_id'] = course_id
        
        # Store in vector database
        vector_store.add_chunks(chunks, embeddings.tolist())
        
        # Store document metadata in MongoDB
        doc = Document(
            filename=filename,
            source_type=file_ext,
            total_chunks=len(chunks),
            uploaded_by=current_user.email,
            course_id=course_id,
            status='completed'
        )
        doc_dict = doc.model_dump()
        doc_dict['uploaded_at'] = doc_dict['uploaded_at'].isoformat()
        await database.documents.insert_one(doc_dict)
        
        processing_time = time.time() - start_time
        
        return {
            "message": f"Successfully processed {filename}",
            "chunks_created": len(chunks),
            "processing_time_ms": round(processing_time * 1000, 2)
        }
        
    except Exception as e:
        logger.error(f"Upload error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@api_router.post("/ingest/web")
async def ingest_url(
    url: str = Form(...),
    database: AsyncIOMotorDatabase = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Crawl and ingest content from a URL.
    """
    try:
        start_time = time.time()
        
        # Parse allowed domains
        allowed_domains = os.environ.get('ALLOW_CRAWL_DOMAINS', '').split(',') if os.environ.get('ALLOW_CRAWL_DOMAINS') else None
        
        # Extract content
        extracted_data = extract_text_from_url(url, allowed_domains)
        
        if not extracted_data:
            raise HTTPException(status_code=400, detail="No content extracted from URL")
        
        # Create chunks
        chunk_size = int(os.environ.get('CHUNK_SIZE', 800))
        chunk_overlap = int(os.environ.get('CHUNK_OVERLAP', 100))
        chunks = create_chunks_with_metadata(extracted_data, chunk_size, chunk_overlap)
        
        # Generate embeddings
        chunk_texts = [chunk['text'] for chunk in chunks]
        embeddings = embedding_model.encode(chunk_texts)
        
        # Add metadata
        for chunk in chunks:
            chunk['uploaded_by'] = current_user.email
            chunk['uploaded_at'] = datetime.now(timezone.utc).isoformat()
        
        # Store in vector database
        vector_store.add_chunks(chunks, embeddings.tolist())
        
        # Store document metadata
        doc = Document(
            filename=url,
            source_type='web',
            total_chunks=len(chunks),
            uploaded_by=current_user.email,
            status='completed'
        )
        doc_dict = doc.model_dump()
        doc_dict['uploaded_at'] = doc_dict['uploaded_at'].isoformat()
        await database.documents.insert_one(doc_dict)
        
        processing_time = time.time() - start_time
        
        return {
            "message": f"Successfully processed URL: {url}",
            "chunks_created": len(chunks),
            "processing_time_ms": round(processing_time * 1000, 2)
        }
        
    except Exception as e:
        logger.error(f"Web ingestion error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

# Query endpoint
@api_router.post("/ask", response_model=QueryResponse)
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
        
        # Retrieve relevant chunks
        k = k_results or int(os.environ.get('K_RESULTS', 8))
        retrieved_chunks = retriever.retrieve(question, k=k, course_id=course_id)
        
        # Generate answer  (async – real OpenAI call or mock)
        answer, citations, tokens_used = await generator.generate_answer(question, retrieved_chunks)
        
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
        latency_ms = (time.time() - start_time) * 1000
        query_log = QueryLog(
            question=question,
            answer=answer,
            user_id=current_user.email,
            user_role=current_user.role,
            sources_used=len(citations),
            latency_ms=latency_ms,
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
        
    except Exception as e:
        logger.error(f"Query error: {str(e)}")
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


@api_router.post("/ask/stream")
async def ask_question_stream(
    question: str = Form(...),
    k_results: Optional[int] = Form(None),
    course_id: Optional[str] = Form(None),
    conversation_id: Optional[str] = Form(None),
    database: AsyncIOMotorDatabase = Depends(get_db),
    background_tasks: BackgroundTasks = None,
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
    retrieved_chunks = retriever.retrieve(question, k=k, course_id=course_id)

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
        """Background task: save messages + query log after stream."""
        try:
            await _save_messages(
                database, conv_id, question,
                stream_log["answer"], stream_log["citations_data"], stream_log["tokens"]
            )
        except Exception as exc:
            logger.warning("message save failed: %s", exc)
        try:
            latency_ms = (time.time() - start_time) * 1000
            query_log = QueryLog(
                question=question,
                answer=stream_log["answer"],
                user_id=current_user.email,
                user_role=current_user.role,
                sources_used=stream_log["citations_count"],
                latency_ms=latency_ms,
                token_count=stream_log["tokens"] if stream_log["tokens"] > 0 else None,
                found_answer=bool(stream_log["answer"].strip()),
            )
            log_dict = query_log.model_dump()
            log_dict["timestamp"] = log_dict["timestamp"].isoformat()
            await database.query_logs.insert_one(log_dict)
        except Exception as exc:
            logger.warning("query log failed: %s", exc)

    if background_tasks is not None:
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
    """Professors see their own courses; students see all available courses."""
    query = (
        {"instructor_id": current_user.email}
        if current_user.role == "professor"
        else {}
    )
    cursor = database.courses.find(query, {"_id": 0}).sort("created_at", -1)
    courses = await cursor.to_list(length=100)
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
    return {"message": "Course deleted"}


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
        
        # Note: ChromaDB doesn't support easy deletion by metadata filter
        # For now, we'll keep chunks in vector store but remove metadata entry
        # In production, you'd want to track chunk IDs for deletion
        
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
    """Health check endpoint."""
    try:
        vector_stats = vector_store.get_stats()
        await database.command('ping')
        return {"status": "healthy", "vector_store": vector_stats, "database": "connected"}
    except Exception as e:
        return {"status": "unhealthy", "error": str(e)}

# Include the router in the main app
app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("shutdown")
async def shutdown_db_client():
    await close_db()
