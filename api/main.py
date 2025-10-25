import os
import sys
from pathlib import Path
from typing import List, Optional
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from loguru import logger

from settings import settings
from rag_pipeline import RAGPipeline
from ingest import DocumentIngester


# Pydantic models
class IngestFolderRequest(BaseModel):
    course_tag: Optional[str] = Field(default=None, description="Course tag for categorization")


class IngestURLsRequest(BaseModel):
    urls: List[str] = Field(..., description="List of URLs to ingest")
    course_tag: Optional[str] = Field(default=None, description="Course tag for categorization")


class ChatRequest(BaseModel):
    question: str = Field(..., description="Student question")
    course_tag: Optional[str] = Field(default=None, description="Filter by course tag")


class ChatResponse(BaseModel):
    answer: str
    citations: List[dict]
    contexts: List[dict]
    success: bool
    latency: float
    debug_info: Optional[dict] = None


# Global instances
rag_pipeline = None
document_ingester = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize models and services on startup."""
    global rag_pipeline, document_ingester
    
    # Configure logging
    log_format = "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>"
    
    # Remove default handler and add custom one
    logger.remove()
    logger.add(sys.stderr, format=log_format, level=settings.log_level)
    
    # Add file logging
    log_file = Path(settings.logs_folder) / "api.log"
    log_file.parent.mkdir(exist_ok=True)
    logger.add(log_file, rotation="1 day", retention="7 days", format=log_format)
    
    logger.info("Starting Prof TA Bot API...")
    logger.info(f"Settings: {settings.model_dump()}")
    
    try:
        # Initialize services
        logger.info("Initializing RAG pipeline...")
        rag_pipeline = RAGPipeline()
        
        logger.info("Initializing document ingester...")
        document_ingester = DocumentIngester()
        
        logger.info("API startup complete!")
        
        yield
        
    except Exception as e:
        logger.error(f"Error during startup: {e}")
        raise
    finally:
        logger.info("Shutting down API...")


# Create FastAPI app
app = FastAPI(
    title="Prof TA Bot API",
    description="RAG-powered teaching assistant for course materials",
    version="1.0.0",
    lifespan=lifespan
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # In production, specify exact origins
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "model": settings.ollama_model}


@app.post("/ingest/folder")
async def ingest_folder(
    request: IngestFolderRequest,
    background_tasks: BackgroundTasks
):
    """Ingest PDFs from the data folder."""
    try:
        data_folder = Path(settings.data_folder)
        if not data_folder.exists():
            raise HTTPException(status_code=404, detail=f"Data folder not found: {data_folder}")
        
        # Check if folder has PDFs
        pdf_files = list(data_folder.glob("*.pdf"))
        if not pdf_files:
            raise HTTPException(status_code=400, detail="No PDF files found in data folder")
        
        # Process in background
        background_tasks.add_task(
            _ingest_folder_background,
            data_folder,
            request.course_tag
        )
        
        return {
            "message": f"Started ingesting {len(pdf_files)} PDF files",
            "files": [f.name for f in pdf_files],
            "course_tag": request.course_tag or settings.default_course_tag
        }
        
    except Exception as e:
        logger.error(f"Error in ingest_folder: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/ingest/urls")
async def ingest_urls(
    request: IngestURLsRequest,
    background_tasks: BackgroundTasks
):
    """Ingest content from URLs."""
    try:
        if not request.urls:
            raise HTTPException(status_code=400, detail="No URLs provided")
        
        # Validate URLs
        valid_urls = []
        for url in request.urls:
            if url.startswith(('http://', 'https://')):
                valid_urls.append(url.strip())
            else:
                logger.warning(f"Skipping invalid URL: {url}")
        
        if not valid_urls:
            raise HTTPException(status_code=400, detail="No valid URLs provided")
        
        # Process in background
        background_tasks.add_task(
            _ingest_urls_background,
            valid_urls,
            request.course_tag
        )
        
        return {
            "message": f"Started ingesting {len(valid_urls)} URLs",
            "urls": valid_urls,
            "course_tag": request.course_tag or settings.default_course_tag
        }
        
    except Exception as e:
        logger.error(f"Error in ingest_urls: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    """Chat with the RAG system."""
    try:
        if not request.question.strip():
            raise HTTPException(status_code=400, detail="Question cannot be empty")
        
        logger.info(f"Received question: {request.question[:100]}...")
        
        # Query the RAG pipeline
        result = rag_pipeline.query(request.question, request.course_tag)
        
        return ChatResponse(**result)
        
    except Exception as e:
        logger.error(f"Error in chat: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/status")
async def get_status():
    """Get system status and statistics."""
    try:
        # Get document count from Qdrant
        try:
            info = rag_pipeline.qdrant_client.get_collection(settings.qdrant_collection_name)
            doc_count = info.points_count
        except Exception as e:
            logger.warning(f"Could not get document count: {e}")
            doc_count = 0
        
        return {
            "status": "running",
            "documents_indexed": doc_count,
            "embedding_model": settings.embedding_model,
            "reranker_model": settings.reranker_model,
            "llm_model": settings.ollama_model,
            "collection_name": settings.qdrant_collection_name
        }
        
    except Exception as e:
        logger.error(f"Error getting status: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# Background task functions
async def _ingest_folder_background(folder_path: Path, course_tag: str):
    """Background task to ingest folder."""
    try:
        logger.info(f"Starting background ingestion of folder: {folder_path}")
        
        chunks = document_ingester.ingest_folder(folder_path, course_tag)
        if chunks:
            success = rag_pipeline.add_documents(chunks)
            if success:
                logger.info(f"Successfully ingested {len(chunks)} chunks from folder")
            else:
                logger.error("Failed to add documents to vector store")
        else:
            logger.warning("No chunks extracted from folder")
            
    except Exception as e:
        logger.error(f"Error in background folder ingestion: {e}")


async def _ingest_urls_background(urls: List[str], course_tag: str):
    """Background task to ingest URLs."""
    try:
        logger.info(f"Starting background ingestion of {len(urls)} URLs")
        
        chunks = document_ingester.ingest_urls(urls, course_tag)
        if chunks:
            success = rag_pipeline.add_documents(chunks)
            if success:
                logger.info(f"Successfully ingested {len(chunks)} chunks from URLs")
            else:
                logger.error("Failed to add documents to vector store")
        else:
            logger.warning("No chunks extracted from URLs")
            
    except Exception as e:
        logger.error(f"Error in background URL ingestion: {e}")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=settings.api_host, port=settings.api_port)