# Database Schema & ERD - ClassroomRAG SaaS

**Version**: 1.0  
**Date**: December 2025  
**Database**: PostgreSQL 15+

---

## 1. Entity Relationship Diagram

```
                                  ┌─────────────────────┐
                                  │       USERS         │
                                  ├─────────────────────┤
                                  │ PK id: UUID         │
                                  │    email: VARCHAR   │──────┐
                                  │    full_name        │      │
                                  │    password_hash    │      │
                                  │    global_role      │      │
                                  │    is_active        │      │
                                  │    created_at       │      │
                                  │    updated_at       │      │
                                  └──────────┬──────────┘      │
                                             │                 │
              ┌──────────────────────────────┼─────────────────┤
              │                              │                 │
              ▼                              │                 │
┌─────────────────────┐                      │                 │
│    WORKSPACES       │                      │                 │
├─────────────────────┤                      │                 │
│ PK id: UUID         │                      │                 │
│    name             │                      │                 │
│    slug: UNIQUE     │◀─────────────────────┘                 │
│ FK owner_id         │                                        │
│    settings: JSONB  │                                        │
│    created_at       │                                        │
│    updated_at       │                                        │
└──────────┬──────────┘                                        │
           │                                                   │
           │ 1:N                                               │
           ▼                                                   │
┌─────────────────────┐                                        │
│ WORKSPACE_MEMBERS   │                                        │
├─────────────────────┤                                        │
│ PK id: UUID         │                                        │
│ FK workspace_id     │────────────────────────────────────────┤
│ FK user_id          │◀───────────────────────────────────────┘
│    role: ENUM       │  (admin, instructor, student)
│    joined_at        │
│    invited_by       │
│ UNIQUE(workspace_id,│
│        user_id)     │
└──────────┬──────────┘
           │
           │
           ▼
┌─────────────────────┐        ┌─────────────────────┐
│      COURSES        │        │  COURSE_ENROLLMENTS │
├─────────────────────┤        ├─────────────────────┤
│ PK id: UUID         │◀───────│ FK course_id        │
│ FK workspace_id     │        │ FK user_id          │
│    name             │        │    role: ENUM       │
│    description      │        │    enrolled_at      │
│    code: VARCHAR    │        │ UNIQUE(course_id,   │
│ FK created_by       │        │        user_id)     │
│    settings: JSONB  │        └─────────────────────┘
│    is_active        │
│    created_at       │
│    updated_at       │
└──────────┬──────────┘
           │
     ┌─────┴─────┬─────────────────┐
     │           │                 │
     ▼           ▼                 ▼
┌────────────┐  ┌──────────────┐  ┌──────────────────┐
│ DOCUMENTS  │  │CONVERSATIONS │  │   QUERY_LOGS     │
├────────────┤  ├──────────────┤  ├──────────────────┤
│ PK id      │  │ PK id        │  │ PK id            │
│ FK course  │  │ FK course_id │  │ FK course_id     │
│ filename   │  │ FK user_id   │  │ FK user_id       │
│ source_type│  │ title        │  │ FK conversation  │
│ source_url │  │ is_active    │  │ question         │
│ version    │  │ created_at   │  │ answer           │
│ content_hash│ │ updated_at   │  │ citations: JSONB │
│ total_chunks│ └──────┬───────┘  │ sources_used     │
│ status     │         │          │ latency_ms       │
│ FK uploaded│         ▼          │ confidence       │
│ error_msg  │  ┌──────────────┐  │ found_answer     │
│ created_at │  │   MESSAGES   │  │ created_at       │
│ updated_at │  ├──────────────┤  └──────────────────┘
└─────┬──────┘  │ PK id        │
      │         │ FK conv_id   │
      │         │ role: ENUM   │
      │         │ content      │
      │         │ citations    │
      │         │ confidence   │
      │         │ latency_ms   │
      │         │ created_at   │
      │         └──────────────┘
      │
      ▼
┌─────────────────────┐
│   INGESTION_JOBS    │
├─────────────────────┤
│ PK id: UUID         │
│ FK document_id      │
│    job_type: ENUM   │
│    status: ENUM     │
│    progress_pct     │
│    error_message    │
│    retry_count      │
│    max_retries      │
│    started_at       │
│    completed_at     │
│    created_at       │
│    metadata: JSONB  │
└─────────────────────┘
```

---

## 2. Table Definitions

### 2.1 users

```sql
CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email VARCHAR(255) NOT NULL UNIQUE,
    full_name VARCHAR(255) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    global_role VARCHAR(50) DEFAULT 'user',  -- 'superadmin', 'user'
    is_active BOOLEAN DEFAULT TRUE,
    email_verified BOOLEAN DEFAULT FALSE,
    last_login_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX idx_users_email ON users(email);
CREATE INDEX idx_users_active ON users(is_active) WHERE is_active = TRUE;
```

### 2.2 workspaces

```sql
CREATE TABLE workspaces (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(255) NOT NULL,
    slug VARCHAR(100) NOT NULL UNIQUE,
    owner_id UUID NOT NULL REFERENCES users(id),
    settings JSONB DEFAULT '{}',
    -- settings: {max_documents, max_courses, llm_model, ...}
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX idx_workspaces_slug ON workspaces(slug);
CREATE INDEX idx_workspaces_owner ON workspaces(owner_id);
```

### 2.3 workspace_members

```sql
CREATE TYPE workspace_role AS ENUM ('admin', 'instructor', 'student');

CREATE TABLE workspace_members (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role workspace_role NOT NULL DEFAULT 'student',
    joined_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    invited_by UUID REFERENCES users(id),
    
    UNIQUE(workspace_id, user_id)
);

CREATE INDEX idx_wm_workspace ON workspace_members(workspace_id);
CREATE INDEX idx_wm_user ON workspace_members(user_id);
```

### 2.4 courses

```sql
CREATE TABLE courses (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    description TEXT,
    code VARCHAR(50),  -- e.g., "CS101"
    created_by UUID NOT NULL REFERENCES users(id),
    settings JSONB DEFAULT '{}',
    -- settings: {k_results, chunk_size, enable_web_search, ...}
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX idx_courses_workspace ON courses(workspace_id);
CREATE INDEX idx_courses_active ON courses(is_active) WHERE is_active = TRUE;
```

### 2.5 course_enrollments

```sql
CREATE TYPE course_role AS ENUM ('instructor', 'student');

CREATE TABLE course_enrollments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    course_id UUID NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role course_role NOT NULL DEFAULT 'student',
    enrolled_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    enrolled_by UUID REFERENCES users(id),
    
    UNIQUE(course_id, user_id)
);

CREATE INDEX idx_ce_course ON course_enrollments(course_id);
CREATE INDEX idx_ce_user ON course_enrollments(user_id);
```

### 2.6 documents

```sql
CREATE TYPE document_source AS ENUM ('pdf', 'docx', 'pptx', 'txt', 'web', 'html');
CREATE TYPE document_status AS ENUM ('pending', 'processing', 'completed', 'failed');

CREATE TABLE documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    course_id UUID NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    filename VARCHAR(500) NOT NULL,
    source_type document_source NOT NULL,
    source_url TEXT,  -- For web sources
    version INTEGER DEFAULT 1,
    content_hash VARCHAR(64),  -- SHA-256 for dedup
    file_size_bytes BIGINT,
    total_chunks INTEGER DEFAULT 0,
    status document_status DEFAULT 'pending',
    uploaded_by UUID NOT NULL REFERENCES users(id),
    error_message TEXT,
    processing_started_at TIMESTAMP WITH TIME ZONE,
    processing_completed_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX idx_docs_course ON documents(course_id);
CREATE INDEX idx_docs_status ON documents(status);
CREATE INDEX idx_docs_hash ON documents(content_hash);
CREATE INDEX idx_docs_uploader ON documents(uploaded_by);
```

### 2.7 ingestion_jobs

```sql
CREATE TYPE job_type AS ENUM ('ingest', 'reindex', 'delete_vectors');
CREATE TYPE job_status AS ENUM ('queued', 'running', 'succeeded', 'failed', 'cancelled');

CREATE TABLE ingestion_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID REFERENCES documents(id) ON DELETE SET NULL,
    job_type job_type NOT NULL,
    status job_status DEFAULT 'queued',
    progress_pct INTEGER DEFAULT 0 CHECK (progress_pct >= 0 AND progress_pct <= 100),
    error_message TEXT,
    retry_count INTEGER DEFAULT 0,
    max_retries INTEGER DEFAULT 3,
    celery_task_id VARCHAR(255),
    started_at TIMESTAMP WITH TIME ZONE,
    completed_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    metadata JSONB DEFAULT '{}'
    -- metadata: {file_path, url, options, ...}
);

CREATE INDEX idx_jobs_document ON ingestion_jobs(document_id);
CREATE INDEX idx_jobs_status ON ingestion_jobs(status);
CREATE INDEX idx_jobs_celery ON ingestion_jobs(celery_task_id);
```

### 2.8 conversations

```sql
CREATE TABLE conversations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    course_id UUID NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title VARCHAR(255),  -- Auto-generated from first message
    is_active BOOLEAN DEFAULT TRUE,
    message_count INTEGER DEFAULT 0,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX idx_conv_course ON conversations(course_id);
CREATE INDEX idx_conv_user ON conversations(user_id);
CREATE INDEX idx_conv_active ON conversations(is_active) WHERE is_active = TRUE;
```

### 2.9 messages

```sql
CREATE TYPE message_role AS ENUM ('user', 'assistant', 'system');

CREATE TABLE messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role message_role NOT NULL,
    content TEXT NOT NULL,
    citations JSONB DEFAULT '[]',
    -- citations: [{source_type, filename, page_number, text_snippet}, ...]
    confidence FLOAT,  -- 0.0 to 1.0
    latency_ms INTEGER,
    tokens_used INTEGER,
    model_used VARCHAR(100),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX idx_msg_conversation ON messages(conversation_id);
CREATE INDEX idx_msg_created ON messages(created_at);
```

### 2.10 query_logs

```sql
CREATE TABLE query_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    course_id UUID REFERENCES courses(id) ON DELETE SET NULL,
    user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    conversation_id UUID REFERENCES conversations(id) ON DELETE SET NULL,
    question TEXT NOT NULL,
    answer TEXT,
    citations JSONB DEFAULT '[]',
    sources_used INTEGER DEFAULT 0,
    latency_ms INTEGER,
    confidence FLOAT,
    found_answer BOOLEAN DEFAULT TRUE,
    retrieval_scores JSONB DEFAULT '[]',
    -- retrieval_scores: [{chunk_id, score, source}, ...]
    model_used VARCHAR(100),
    tokens_used INTEGER,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX idx_ql_course ON query_logs(course_id);
CREATE INDEX idx_ql_user ON query_logs(user_id);
CREATE INDEX idx_ql_created ON query_logs(created_at);
-- Partitioning by month recommended for large datasets
```

### 2.11 refresh_tokens

```sql
CREATE TABLE refresh_tokens (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash VARCHAR(255) NOT NULL UNIQUE,
    device_info VARCHAR(500),
    ip_address INET,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    revoked_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX idx_rt_user ON refresh_tokens(user_id);
CREATE INDEX idx_rt_token ON refresh_tokens(token_hash);
CREATE INDEX idx_rt_expires ON refresh_tokens(expires_at);
```

---

## 3. Qdrant Vector Schema

### Collection: `classroom_rag`

```json
{
  "collection_name": "classroom_rag",
  "vectors": {
    "size": 384,
    "distance": "Cosine"
  },
  "payload_schema": {
    "workspace_id": "keyword",
    "course_id": "keyword",
    "document_id": "keyword",
    "document_version": "integer",
    "chunk_index": "integer",
    "text": "text",
    "source_type": "keyword",
    "filename": "keyword",
    "page_number": "integer",
    "section": "keyword",
    "heading": "keyword",
    "uploaded_by": "keyword",
    "created_at": "datetime"
  },
  "indexes": [
    {"field_name": "workspace_id", "type": "keyword"},
    {"field_name": "course_id", "type": "keyword"},
    {"field_name": "document_id", "type": "keyword"}
  ]
}
```

### Query Filter Example

```python
# Filter by course when searching
filter = Filter(
    must=[
        FieldCondition(
            key="course_id",
            match=MatchValue(value="course-uuid-here")
        )
    ]
)
```

---

## 4. Migration Strategy

### 4.1 Alembic Migrations

```
migrations/
├── versions/
│   ├── 001_initial_schema.py
│   ├── 002_add_workspaces.py
│   ├── 003_add_courses.py
│   ├── 004_add_documents.py
│   ├── 005_add_conversations.py
│   └── 006_add_ingestion_jobs.py
├── env.py
└── alembic.ini
```

### 4.2 Data Migration from MongoDB

```python
# One-time migration script
async def migrate_from_mongodb():
    # 1. Migrate users
    for user in await mongo_db.users.find():
        pg_user = User(
            id=user['id'],
            email=user['email'],
            ...
        )
        session.add(pg_user)
    
    # 2. Create default workspace for existing users
    # 3. Migrate documents to default workspace/course
    # 4. Migrate query_logs
    # 5. Update vector payloads with workspace_id/course_id
```

---

## 5. Indexes Summary

| Table | Index | Columns | Type |
|-------|-------|---------|------|
| users | idx_users_email | email | B-tree |
| workspaces | idx_workspaces_slug | slug | B-tree |
| workspace_members | idx_wm_workspace | workspace_id | B-tree |
| workspace_members | idx_wm_user | user_id | B-tree |
| courses | idx_courses_workspace | workspace_id | B-tree |
| documents | idx_docs_course | course_id | B-tree |
| documents | idx_docs_hash | content_hash | B-tree |
| ingestion_jobs | idx_jobs_status | status | B-tree |
| conversations | idx_conv_course | course_id | B-tree |
| messages | idx_msg_conversation | conversation_id | B-tree |
| query_logs | idx_ql_created | created_at | B-tree |

---

**END OF DATABASE SCHEMA**
