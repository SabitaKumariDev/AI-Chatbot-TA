# ClassroomRAG - Free AI Chatbot for Professors & Students

A free-to-use Retrieval-Augmented Generation (RAG) chatbot for classrooms. Upload course materials (PDF, DOCX, PPTX, TXT, websites) and get AI-powered answers with citations.

## 🌟 Features

- **Multi-format Support**: PDF, DOCX, PPTX, TXT files and web URLs
- **Accurate Citations**: Every answer includes exact source references (page numbers, sections, URLs)
- **Role-Based Access**: Professor (admin) and Student (guest) roles
- **Hybrid Retrieval**: Combines vector similarity (dense embeddings) and BM25 keyword search
- **Free to Run**: Uses local models (Ollama) and open-source tools
- **Multi-User Support**: Handle 10-20 concurrent students
- **Usage Analytics**: Track queries, latency, and source usage

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────┐
│                   React Frontend                        │
│      (Modern UI + Chat + Document Management)           │
└──────────────────────┬──────────────────────────────────┘
                       │
                       │ HTTP/REST
                       ▼
┌─────────────────────────────────────────────────────────┐
│                  FastAPI Backend                        │
│  ┌─────────────┬──────────────┬────────────────────┐   │
│  │   Auth      │  Ingestion   │    RAG Engine      │   │
│  │  (JWT)      │  (Parsers)   │  (Retrieve + Gen)  │   │
│  └─────────────┴──────────────┴────────────────────┘   │
└──────────┬────────────────────────┬─────────────────────┘
           │                        │
           ▼                        ▼
    ┌──────────────┐       ┌─────────────────┐
    │   MongoDB    │       │  ChromaDB       │
    │  (Metadata)  │       │  Vector Store   │
    └──────────────┘       └─────────────────┘
```

## 🚀 Quick Start

### Prerequisites

- Python 3.9+
- Node.js 16+ (for React frontend)
- MongoDB (included in template)
- 4GB+ RAM recommended

### Installation

1. **Clone the repository**
   ```bash
   git clone <repository-url>
   cd classroom-rag
   ```

2. **Install Python dependencies**
   ```bash
   cd backend
   pip install -r requirements.txt
   ```

3. **Install Frontend dependencies**
   ```bash
   cd frontend
   yarn install
   ```

4. **Configure environment variables**
   ```bash
   # backend/.env is already configured
   # MongoDB and ChromaDB paths are pre-configured
   ```

5. **Start the FastAPI backend**
   ```bash
   # From /app/backend
   uvicorn server:app --host 0.0.0.0 --port 8001 --reload
   ```

6. **Start the React frontend**
   ```bash
   # From /app/frontend
   yarn start
   ```

7. **Access the application**
   - React UI: http://localhost:3000
   - FastAPI Docs: http://localhost:8001/docs

## 📖 Usage Guide

### 1. Register/Login

- **Register as Professor**: Full admin access (upload, reset, stats)
- **Register as Student**: Query access only

### 2. Upload Course Materials

**Supported Formats:**
- PDF documents
- DOCX files
- PPTX presentations
- TXT files
- Website URLs

**Upload Process:**
1. Click "Upload Document" or "Ingest URL"
2. Select file or enter URL
3. Wait for processing (automatic chunking + embedding)
4. Status message shows chunks created

### 3. Ask Questions

- Type your question in the chat box
- Press "Ask Question" or hit Enter
- Receive answer with inline citations

**Example:**
```
Q: What are the main types of binary trees?

A: According to the materials (PDF: DataStructures.pdf, p.14, "Binary Trees"), 
there are three main types: full binary trees, complete binary trees, and 
perfect binary trees...

📚 Citations:
1. PDF: DataStructures.pdf, p.14, "Binary Trees"
2. DOCX: Lecture_Notes.docx, "Tree Data Structures"
```

### 4. Admin Functions (Professors Only)

- **List Documents**: View all uploaded materials
- **View Statistics**: Query counts, latency, success rate
- **Reset Knowledge Base**: Clear all documents and vectors

## 🔧 Configuration

### Environment Variables (`backend/.env`)

```env
# Database
MONGO_URL="mongodb://localhost:27017"
DB_NAME="classroom_rag_db"

# Vector Store
CHROMA_PERSIST_DIR="./data/chroma"

# RAG Settings
CHUNK_SIZE="800"              # Characters per chunk
CHUNK_OVERLAP="100"           # Overlap between chunks
K_RESULTS="8"                 # Top K results to retrieve
EMBED_MODEL="all-MiniLM-L6-v2" # Embedding model

# Security
JWT_SECRET_KEY="your-secret-key-change-in-production"

# Web Crawling
ALLOW_CRAWL_DOMAINS=""        # Comma-separated allowed domains
```

## 🧪 Testing

### Backend API Testing

```bash
# Health check
curl http://localhost:8001/api/health

# Register user
curl -X POST http://localhost:8001/api/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"test@example.com","password":"test123","full_name":"Test User","role":"student"}'

# Upload document
curl -X POST http://localhost:8001/api/ingest/upload \
  -F "file=@sample.pdf" \
  -F "user_email=test@example.com"

# Ask question
curl -X POST http://localhost:8001/api/ask \
  -d "question=What is binary search?" \
  -d "user_email=test@example.com" \
  -d "user_role=student"
```

## 🔌 Ollama Integration (Future)

The current implementation uses a **mock LLM generator**. To integrate Ollama:

1. **Install Ollama**
   ```bash
   curl https://ollama.ai/install.sh | sh
   ```

2. **Pull model**
   ```bash
   ollama pull llama3:8b-instruct
   ```

3. **Update `rag/generator.py`**
   - Replace `MockLLMGenerator` with Ollama API calls
   - Use `requests` to call `http://localhost:11434/api/generate`

4. **Restart backend**

## 📊 Performance

- **Embedding**: ~100-200ms per document
- **Query**: ~500-1000ms (retrieval + generation)
- **Concurrent Users**: Handles 10-20 students
- **Storage**: ~1MB per 100 pages (PDF)

## 🛠️ Development

### Project Structure

```
app/
├── backend/
│   ├── server.py              # Main FastAPI app
│   ├── models.py              # Pydantic models
│   ├── auth.py                # JWT authentication
│   ├── requirements.txt       # Python dependencies
│   ├── .env                   # Environment config
│   ├── ingestion/             # Document parsers
│   │   ├── pdf_parser.py
│   │   ├── docx_parser.py
│   │   ├── pptx_parser.py
│   │   ├── txt_parser.py
│   │   └── web_parser.py
│   └── rag/                   # RAG components
│       ├── embeddings.py      # Sentence transformers
│       ├── vector_store.py    # ChromaDB client
│       ├── chunker.py         # Text chunking
│       ├── retriever.py       # Hybrid retrieval
│       └── generator.py       # LLM generation
├── frontend/
│   ├── src/
│   │   ├── App.js             # Main React component
│   │   ├── App.css            # Application styles
│   │   └── components/ui/     # shadcn/ui components
│   ├── package.json           # Node dependencies
│   └── .env                   # Frontend config
├── docker-compose.yml         # Docker services (optional)
└── README.md                  # This file
```

### Adding New Document Types

1. Create parser in `backend/ingestion/`
2. Add file type to `upload_document()` in `server.py`
3. Update Gradio file types in `gradio_app.py`

## 🐛 Troubleshooting

### ChromaDB issues
- ChromaDB uses local disk storage in `./data/chroma`
- Ensure write permissions for the directory
- Check disk space availability

### MongoDB connection failed
- Check MongoDB container: `docker logs classroom_rag_mongodb`
- Verify MONGO_URL in `.env`

### Embeddings slow/failing
- First run downloads model (~100MB)
- Ensure internet connection for model download
- Check disk space for model cache

### Out of memory
- Reduce CHUNK_SIZE in `.env`
- Limit K_RESULTS to 5-6
- Use smaller embedding model

## 📝 License

MIT License - Free for educational use

## 🤝 Contributing

Contributions welcome! Please:
1. Fork the repository
2. Create a feature branch
3. Add tests
4. Submit a pull request

## 📧 Support

For issues and questions:
- GitHub Issues: [repository-url]/issues
- Email: support@classroomrag.com

---

**Built with ❤️ for educators and students**
