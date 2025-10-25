# Prof TA Bot 🤖

A production-ready RAG (Retrieval-Augmented Generation) chatbot designed for educational settings. Professors can upload course materials (PDFs, websites) and students can chat with an AI teaching assistant that provides accurate, cited answers from these materials.

## Features ✨

- **CPU-Optimized**: Runs entirely on CPU without requiring paid APIs
- **Multi-Source Ingestion**: Supports PDFs (with page citations) and websites (with URL citations)
- **Hybrid Search**: Combines vector similarity and BM25 for optimal retrieval
- **Smart Reranking**: Uses cross-encoder reranking for improved relevance
- **Citations Required**: Always provides source citations or clearly states when information isn't found
- **Course Filtering**: Organize materials by course tags
- **Production Ready**: Full Docker setup with logging, health checks, and monitoring

## Architecture 🏗️

```
┌─────────────────┐    ┌─────────────────┐    ┌─────────────────┐
│   Streamlit UI  │───▶│   FastAPI       │───▶│     Qdrant      │
│   (Port 8501)   │    │   (Port 8000)   │    │   (Port 6333)   │
└─────────────────┘    └─────────────────┘    └─────────────────┘
                                │
                                ▼
                       ┌─────────────────┐
                       │     Ollama      │
                       │   (Port 11434)  │
                       └─────────────────┘
```

### Tech Stack
- **Backend**: FastAPI with async support
- **Frontend**: Streamlit with chat interface
- **Vector Database**: Qdrant (Docker container)
- **LLM**: Ollama with Llama 3.1 8B (quantized for CPU)
- **Embeddings**: BAAI/bge-small-en-v1.5 (384D, CPU-friendly)
- **Reranker**: BAAI/bge-reranker-base (CrossEncoder)

## Quick Start 🚀

### Prerequisites
- Docker and Docker Compose
- At least 8GB RAM (16GB recommended for smooth performance)
- CPU with 4+ cores recommended

### 1. Clone and Setup
```bash
git clone <your-repo>
cd prof-ta-bot

# Create data directory for PDFs
mkdir -p data

# Copy environment file
cp .env.example .env
```

### 2. Start Services
```bash
# Start all services (first run will take 5-10 minutes to download models)
docker-compose up -d

# Check service status
docker-compose ps

# View logs
docker-compose logs -f api
```

### 3. Access the Application
- **UI**: http://localhost:8501 (Streamlit interface)
- **API**: http://localhost:8000 (FastAPI docs at /docs)
- **Qdrant**: http://localhost:6333/dashboard (Vector database admin)
- **Ollama**: http://localhost:11434 (LLM API)

## Usage Guide 📚

### For Professors (Content Upload)

1. **Upload PDFs**:
   - Place PDF files in the `/data` folder
   - Use the Streamlit sidebar to trigger ingestion
   - Files are processed with page number metadata

2. **Add Websites**:
   - Enter URLs in the sidebar (one per line)
   - Content is scraped and cleaned automatically
   - Section headers are preserved for better citations

3. **Course Organization**:
   - Set course tags (e.g., "CS101", "MATH205") to organize materials
   - Students can filter by course when asking questions

### For Students (Chat Interface)

1. **Ask Questions**: Natural language questions about course materials
2. **Get Cited Answers**: All responses include source citations
3. **View Sources**: Expandable panel shows all referenced materials
4. **Debug Context**: Optional panel shows retrieved text chunks with relevance scores

### Example Questions
- "What are the key concepts in Chapter 3?"
- "How do I implement a binary search tree?"
- "What's the deadline for the final project?"
- "Explain the difference between supervised and unsupervised learning"

## Configuration ⚙️

### Environment Variables (.env)

```bash
# Core Settings
OLLAMA_MODEL=llama3.1:8b-instruct
EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
RERANKER_MODEL=BAAI/bge-reranker-base

# Performance Tuning
CHUNK_SIZE=1000
CHUNK_OVERLAP=120
VECTOR_TOP_K=12
BM25_TOP_K=12
FINAL_TOP_K=8

# LLM Settings
MAX_TOKENS=350
TEMPERATURE=0.2
NUM_CTX=3072
```

### CPU Performance Optimization

The system is optimized for CPU-only deployment:

1. **Quantized Models**: Uses Q4_K_M quantization for Llama 3.1
2. **Small Embeddings**: 384-dimensional embeddings instead of 1024+
3. **Aggressive Reranking**: Reduces context size before LLM generation
4. **Efficient Chunking**: Optimized chunk sizes for retrieval vs. generation

### Alternative Models (for slower hardware)

If Llama 3.1 8B is too slow, try these smaller models:

```bash
# Faster alternatives
OLLAMA_MODEL=phi3:3.8b-instruct      # Microsoft Phi-3 (faster)
OLLAMA_MODEL=qwen2.5:3b-instruct     # Qwen 2.5 (very fast)
OLLAMA_MODEL=gemma2:2b-instruct      # Gemma 2B (fastest)
```

## API Reference 🔧

### Endpoints

#### Health Check
```bash
GET /health
```

#### Ingest PDFs
```bash
POST /ingest/folder
Content-Type: application/json

{
  "course_tag": "CS101"  # optional
}
```

#### Ingest URLs
```bash
POST /ingest/urls
Content-Type: application/json

{
  "urls": ["https://example.com/notes", "https://example.com/syllabus"],
  "course_tag": "CS101"  # optional
}
```

#### Chat
```bash
POST /chat
Content-Type: application/json

{
  "question": "What is machine learning?",
  "course_tag": "CS101"  # optional filter
}
```

**Response**:
```json
{
  "answer": "Machine learning is...",
  "citations": [
    {
      "source_type": "pdf",
      "title": "ML_Textbook",
      "citation": "[ML_Textbook p.15]",
      "page": 15
    }
  ],
  "contexts": [...],
  "success": true,
  "latency": 2.34
}
```

## Project Structure 📁

```
prof-ta-bot/
├── docker-compose.yml          # Main orchestration
├── .env.example               # Environment template
├── data/                      # PDF upload directory
├── logs/                      # Application logs
├── api/                       # FastAPI backend
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── main.py               # FastAPI routes
│   ├── rag_pipeline.py       # Core RAG logic
│   ├── ingest.py            # Document processing
│   └── settings.py          # Configuration
├── ui/                       # Streamlit frontend
│   ├── Dockerfile
│   ├── requirements.txt
│   └── app.py              # Streamlit app
└── README.md
```

## Monitoring & Debugging 🔍

### Logs
```bash
# View API logs
docker-compose logs -f api

# View UI logs  
docker-compose logs -f ui

# View all logs
docker-compose logs -f
```

### Health Checks
- API: http://localhost:8000/health
- System Status: http://localhost:8000/status
- Qdrant Dashboard: http://localhost:6333/dashboard

### Performance Metrics

The system logs detailed metrics for each query:
- **Search Latency**: Time for hybrid search
- **Rerank Latency**: Time for cross-encoder reranking  
- **Generation Latency**: Time for LLM response
- **Total Latency**: End-to-end response time
- **Retrieved Documents**: Number and IDs of source documents
- **Relevance Scores**: Vector, BM25, RRF, and rerank scores

## Troubleshooting 🛠️

### Common Issues

1. **"API Disconnected" in UI**
   ```bash
   # Check if API is running
   curl http://localhost:8000/health
   
   # Restart API service
   docker-compose restart api
   ```

2. **Ollama Model Download Fails**
   ```bash
   # Manual model download
   docker-compose exec ollama ollama pull llama3.1:8b-instruct
   ```

3. **Out of Memory Errors**
   ```bash
   # Use smaller model
   OLLAMA_MODEL=phi3:3.8b-instruct
   
   # Reduce context size
   NUM_CTX=2048
   MAX_TOKENS=200
   ```

4. **Slow Performance**
   ```bash
   # Reduce retrieval size
   FINAL_TOP_K=4
   
   # Use smaller chunks
   CHUNK_SIZE=800
   ```

5. **PDF Processing Fails**
   - Ensure PDFs are text-based (not scanned images)
   - Check file permissions in `/data` directory
   - View ingestion logs: `docker-compose logs -f api`

### Resource Requirements

**Minimum**:
- 8GB RAM
- 4 CPU cores
- 20GB disk space

**Recommended**:
- 16GB RAM
- 8 CPU cores  
- 50GB disk space

## Development 🔨

### Local Development Setup

```bash
# Run individual services for development
cd api
pip install -r requirements.txt
uvicorn main:app --reload --port 8000

cd ui  
pip install -r requirements.txt
streamlit run app.py --server.port 8501
```

### Adding New Models

1. **New LLM Models**:
   ```bash
   # Add to Ollama
   docker-compose exec ollama ollama pull your-model:tag
   
   # Update environment
   OLLAMA_MODEL=your-model:tag
   ```

2. **New Embedding Models**:
   - Update `EMBEDDING_MODEL` in settings
   - Ensure model dimension matches Qdrant collection
   - May require collection recreation

### Extending Functionality

- **New Document Types**: Extend `DocumentIngester` class
- **Custom Rerankers**: Swap `CrossEncoder` in `RAGPipeline`
- **Additional Filters**: Add metadata fields and UI controls
- **Custom Prompts**: Modify system prompt in `generate_answer()`

## License 📄

[Add your license here]

## Contributing 🤝

[Add contribution guidelines]

## Support 💬

[Add support information]