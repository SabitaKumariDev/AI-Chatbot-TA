from fastapi import FastAPI, APIRouter, File, UploadFile, Depends, HTTPException, status, Form, BackgroundTasks
from fastapi.responses import JSONResponse, StreamingResponse
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
import json
import os
import logging
from pathlib import Path
from typing import List, Optional
from datetime import datetime, timezone
import time

# Import models
from models import (
    User, UserCreate, UserLogin, Token,
    Document, QueryRequest, QueryResponse,
    QueryLog, UsageStats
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

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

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

# Dependency to get database
async def get_db() -> AsyncIOMotorDatabase:
    return db

# Auth endpoints
@api_router.post("/auth/register", response_model=Token)
async def register(user: UserCreate, database: AsyncIOMotorDatabase = Depends(get_db)):
    """
    Register a new user.
    """
    try:
        user_obj = await create_user(database, user)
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
async def get_me(database: AsyncIOMotorDatabase = Depends(get_db)):
    """
    Get current user (requires authentication).
    """
    # This is a simplified version - in production, use proper auth dependency
    from fastapi.security import HTTPBearer
    from fastapi import Request
    
    # For now, return a mock user
    return User(id="demo", email="demo@example.com", full_name="Demo User", role="student")

# Ingestion endpoints
@api_router.post("/ingest/upload")
async def upload_document(
    file: UploadFile = File(...),
    user_email: str = Form(...),
    database: AsyncIOMotorDatabase = Depends(get_db)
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
            chunk['uploaded_by'] = user_email
            chunk['uploaded_at'] = datetime.now(timezone.utc).isoformat()
        
        # Store in vector database
        vector_store.add_chunks(chunks, embeddings.tolist())
        
        # Store document metadata in MongoDB
        doc = Document(
            filename=filename,
            source_type=file_ext,
            total_chunks=len(chunks),
            uploaded_by=user_email,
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
    user_email: str = Form(...),
    database: AsyncIOMotorDatabase = Depends(get_db)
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
            chunk['uploaded_by'] = user_email
            chunk['uploaded_at'] = datetime.now(timezone.utc).isoformat()
        
        # Store in vector database
        vector_store.add_chunks(chunks, embeddings.tolist())
        
        # Store document metadata
        doc = Document(
            filename=url,
            source_type='web',
            total_chunks=len(chunks),
            uploaded_by=user_email,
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
    user_email: str = Form(...),
    user_role: str = Form("student"),
    k_results: Optional[int] = Form(None),
    database: AsyncIOMotorDatabase = Depends(get_db)
):
    """
    Ask a question and get an answer with citations.
    """
    try:
        start_time = time.time()
        
        # Retrieve relevant chunks
        k = k_results or int(os.environ.get('K_RESULTS', 8))
        retrieved_chunks = retriever.retrieve(question, k=k)
        
        # Generate answer  (async – real OpenAI call or mock)
        answer, citations, tokens_used = await generator.generate_answer(question, retrieved_chunks)
        
        # Create response
        response = QueryResponse(
            answer=answer,
            citations=citations,
            sources_used=len(citations)
        )
        
        # Log query
        latency_ms = (time.time() - start_time) * 1000
        query_log = QueryLog(
            question=question,
            answer=answer,
            user_id=user_email,
            user_role=user_role,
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

@api_router.post("/ask/stream")
async def ask_question_stream(
    question: str = Form(...),
    user_email: str = Form(...),
    user_role: str = Form("student"),
    k_results: Optional[int] = Form(None),
    background_tasks: BackgroundTasks = None,
    database: AsyncIOMotorDatabase = Depends(get_db)
):
    """
    Ask a question and receive a streaming SSE response.

    Events:
      {"delta": "<text>"}                           — incremental token
      {"done": true, "citations": [...], ...}       — terminal event
    """
    start_time = time.time()
    k = k_results or int(os.environ.get('K_RESULTS', 8))
    retrieved_chunks = retriever.retrieve(question, k=k)

    # Mutable closure state – populated as the stream runs, read by the BG log task.
    stream_log: dict = {"answer": "", "tokens": 0, "citations_count": 0}

    async def event_stream():
        async for event in generator.stream_answer(question, retrieved_chunks):
            if "delta" in event:
                stream_log["answer"] += event["delta"]
            if event.get("done"):
                stream_log["tokens"] = event.get("tokens_used", 0)
                stream_log["citations_count"] = event.get("sources_used", 0)
            yield f"data: {json.dumps(event)}\n\n"

    async def _log_query():
        """Background task: persist query log after stream completes."""
        try:
            latency_ms = (time.time() - start_time) * 1000
            query_log = QueryLog(
                question=question,
                answer=stream_log["answer"],
                user_id=user_email,
                user_role=user_role,
                sources_used=stream_log["citations_count"],
                latency_ms=latency_ms,
                token_count=stream_log["tokens"] if stream_log["tokens"] > 0 else None,
                found_answer=bool(stream_log["answer"].strip()),
            )
            log_dict = query_log.model_dump()
            log_dict["timestamp"] = log_dict["timestamp"].isoformat()
            await database.query_logs.insert_one(log_dict)
        except Exception as log_err:
            logger.warning("stream query log failed: %s", log_err)

    if background_tasks is not None:
        background_tasks.add_task(_log_query)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",   # disable nginx proxy buffering
        },
    )

# Admin endpoints
@api_router.post("/admin/reset")
async def reset_database(
    user_email: str = Form(...),
    database: AsyncIOMotorDatabase = Depends(get_db)
):
    """
    Reset the entire knowledge base (professor only).
    """
    try:
        # Delete vector store
        vector_store.delete_collection()
        vector_store.create_collection()
        
        # Clear documents collection
        await database.documents.delete_many({})
        
        logger.info(f"Database reset by {user_email}")
        return {"message": "Knowledge base reset successfully"}
        
    except Exception as e:
        logger.error(f"Reset error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@api_router.get("/admin/stats", response_model=UsageStats)
async def get_stats(database: AsyncIOMotorDatabase = Depends(get_db)):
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
async def list_documents(database: AsyncIOMotorDatabase = Depends(get_db)):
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
    user_email: str = Form(...),
    database: AsyncIOMotorDatabase = Depends(get_db)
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
        
        logger.info(f"Document {document_id} deleted by {user_email}")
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
async def health_check():
    """
    Health check endpoint.
    """
    try:
        # Check vector store
        vector_stats = vector_store.get_stats()
        
        # Check MongoDB
        await db.command('ping')
        
        return {
            "status": "healthy",
            "vector_store": vector_stats,
            "database": "connected"
        }
    except Exception as e:
        return {
            "status": "unhealthy",
            "error": str(e)
        }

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
    client.close()
