from pydantic import BaseModel, Field, ConfigDict
from typing import List, Optional, Dict, Any
from datetime import datetime
import uuid

# Auth Models
class UserBase(BaseModel):
    email: str
    full_name: str
    role: str  # 'professor' or 'student'

class UserCreate(UserBase):
    password: str

class UserLogin(BaseModel):
    email: str
    password: str

class User(UserBase):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    created_at: datetime = Field(default_factory=datetime.utcnow)

class Token(BaseModel):
    access_token: str
    token_type: str
    user: User

# Document Models
class DocumentMetadata(BaseModel):
    source_type: str  # 'pdf', 'docx', 'pptx', 'txt', 'web'
    filename: Optional[str] = None
    url: Optional[str] = None
    title: Optional[str] = None
    page_number: Optional[int] = None
    section: Optional[str] = None
    heading: Optional[str] = None
    chunk_index: int
    total_chunks: int
    uploaded_by: str
    uploaded_at: datetime = Field(default_factory=datetime.utcnow)

class DocumentChunk(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    text: str
    metadata: DocumentMetadata
    embedding: Optional[List[float]] = None

class Document(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    filename: str
    source_type: str
    total_chunks: int
    uploaded_by: str
    uploaded_at: datetime = Field(default_factory=datetime.utcnow)
    status: str = 'processing'  # 'processing', 'completed', 'failed'

# RAG Models
class Citation(BaseModel):
    source_type: str
    filename: Optional[str] = None
    url: Optional[str] = None
    page_number: Optional[int] = None
    section: Optional[str] = None
    heading: Optional[str] = None
    text_snippet: str

class QueryRequest(BaseModel):
    question: str
    k_results: Optional[int] = 8

class QueryResponse(BaseModel):
    answer: str
    citations: List[Citation]
    sources_used: int
    query_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: datetime = Field(default_factory=datetime.utcnow)

# Admin Models
class QueryLog(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    question: str
    answer: str
    user_id: str
    user_role: str
    sources_used: int
    latency_ms: float
    token_count: Optional[int] = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    found_answer: bool = True

class UsageStats(BaseModel):
    total_queries: int
    queries_today: int
    avg_latency_ms: float
    not_found_rate: float
    top_sources: List[Dict[str, Any]]
    queries_by_day: List[Dict[str, Any]]
