from pydantic import BaseModel, Field, ConfigDict
from typing import List, Optional, Dict, Any
from datetime import datetime, timezone
import uuid

# ─── Auth Models ──────────────────────────────────────────────────────────────

class UserBase(BaseModel):
    email: str
    full_name: str
    role: str  # 'professor' or 'student'

class UserCreate(UserBase):
    password: str

class RegisterRequest(BaseModel):
    """Registration request — role is never user-controlled directly."""
    email: str
    full_name: str
    password: str
    professor_code: Optional[str] = None  # matches PROFESSOR_CODE env var to get professor role

class UserLogin(BaseModel):
    email: str
    password: str

class User(UserBase):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class Token(BaseModel):
    access_token: str
    token_type: str
    user: User

# ─── Tenant Models ────────────────────────────────────────────────────────────

class Workspace(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    description: str = ""
    owner_id: str  # user email
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

class Course(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    workspace_id: Optional[str] = None
    name: str
    code: str           # e.g., "CS101"
    description: str = ""
    instructor_id: str  # user email
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

class Enrollment(BaseModel):
    """Represents a student's enrollment in a course."""
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    student_email: str
    course_id: str
    enrolled_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    enrolled_by: str  # professor email who enrolled the student

class IngestionJob(BaseModel):
    """Tracks the lifecycle of an async ingestion job."""
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str                          # user email
    workspace_id: Optional[str] = None
    course_id: Optional[str] = None
    input_type: str                        # 'file' or 'url'
    filename: Optional[str] = None         # original filename (file uploads)
    file_ext: Optional[str] = None         # e.g. 'pdf', 'docx'
    url: Optional[str] = None              # source URL
    temp_file_path: Optional[str] = None   # transient — cleaned after processing
    status: str = 'queued'                 # queued | processing | completed | failed | retrying
    progress: int = 0                      # 0-100
    current_step: str = 'queued'           # queued | parsing | chunking | embedding | indexing | completed | failed
    error: Optional[str] = None
    document_id: Optional[str] = None
    chunks_created: Optional[int] = None
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


# ─── Document Models ──────────────────────────────────────────────────────────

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
    course_id: Optional[str] = None
    uploaded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    status: str = 'processing'  # 'processing', 'completed', 'failed'

# ─── Conversation Models ──────────────────────────────────────────────────────

class Conversation(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str          # owner email
    title: str            # first 60 chars of first question
    course_id: Optional[str] = None
    message_count: int = 0
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

class ConversationMessage(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    conversation_id: str
    role: str        # "user" | "assistant"
    content: str
    citations: Optional[List[Dict]] = None   # only for assistant messages
    tokens_used: Optional[int] = None
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

# ─── RAG Models ───────────────────────────────────────────────────────────────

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
    conversation_id: Optional[str] = None
    query_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

# ─── Admin Models ─────────────────────────────────────────────────────────────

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
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    found_answer: bool = True

class UsageStats(BaseModel):
    total_queries: int
    queries_today: int
    avg_latency_ms: float
    not_found_rate: float
    top_sources: List[Dict[str, Any]]
    queries_by_day: List[Dict[str, Any]]
