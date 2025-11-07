# ClassroomRAG - Quick Start Guide

## \ud83d\ude80 Get Started in 5 Minutes

### Current Status
\u2705 Backend API: Running on port 8001
\u2705 React Frontend: Running on port 3000  
\u2705 MongoDB: Running locally
\u2705 ChromaDB: Embedded vector store

### Access the Application

**React Interface**: http://localhost:3000 (or use Preview button)
**API Documentation**: http://localhost:8001/docs
**Health Check**: http://localhost:8001/api/health

## \ud83c\udfaf Quick Demo

### 1. Register as Professor

1. Open React UI at http://localhost:3000 (or click Preview button)
2. Click "Register" tab
3. Fill in details:
   - Email: `professor@university.edu`
   - Password: `test123`
   - Full Name: `Dr. Jane Smith`
   - Role: Select **professor**
4. Click "Register"

### 2. Upload Course Materials

**Option A: Upload Sample Documents**

We've included sample documents in `/app/sample_docs/`:
- `data_structures.txt` - Data structures lecture notes
- `algorithms.txt` - Algorithms study guide

Upload these using the "Upload Document" section.

**Option B: Create Your Own**

Create a simple text file:
```bash
cat > /tmp/course_intro.txt << 'EOF'
Introduction to Computer Science

Course Overview:
This course covers fundamental concepts in computer science including
algorithms, data structures, and programming paradigms.

Prerequisites:
- Basic mathematics
- Logical thinking
- No prior programming experience required

Topics:
1. Variables and Data Types
2. Control Structures
3. Functions and Recursion
4. Object-Oriented Programming
5. Algorithm Analysis
EOF
```

Then upload via the React interface Upload tab.

### 3. Ask Questions

Once documents are uploaded, try these questions:

**Question 1**: "What is a binary search tree?"
**Expected**: Answer with citations from data_structures.txt

**Question 2**: "What is the time complexity of merge sort?"
**Expected**: Answer with citations from algorithms.txt  

**Question 3**: "What are the course prerequisites?"
**Expected**: Answer from your uploaded course_intro.txt

### 4. View Statistics (Professor Only)

In the "Admin Panel" accordion:
- Click "View Statistics" to see query counts and latency
- Click "List Documents" to see all uploaded materials
- Use "Reset Knowledge Base" to clear all data

## \ud83d\udcda Testing with Sample Data

Upload sample documents:

```bash
# Using curl to upload
curl -X POST http://localhost:8001/api/ingest/upload \
  -F "file=@/app/sample_docs/data_structures.txt" \
  -F "user_email=professor@university.edu"

curl -X POST http://localhost:8001/api/ingest/upload \
  -F "file=@/app/sample_docs/algorithms.txt" \
  -F "user_email=professor@university.edu"
```

Ask a question:

```bash
curl -X POST http://localhost:8001/api/ask \
  -d "question=What is the time complexity of binary search?" \
  -d "user_email=professor@university.edu" \
  -d "user_role=professor"
```

## \ud83d\udd27 Service Management

### Check Status
```bash
sudo supervisorctl status
```

### Restart Services
```bash
# Restart backend
sudo supervisorctl restart backend

# Restart React frontend
sudo supervisorctl restart frontend

# Restart both
sudo supervisorctl restart backend frontend
```

### View Logs
```bash
# Backend logs
tail -f /var/log/supervisor/backend.err.log
tail -f /var/log/supervisor/backend.out.log

# Frontend logs
tail -f /var/log/supervisor/frontend.err.log
tail -f /var/log/supervisor/frontend.out.log
```

## \ud83d\udc1b Common Issues

### Issue: "Not found in provided materials"
**Solution**: Make sure documents are uploaded first. Check "List Documents" in admin panel.

### Issue: React interface not loading
**Solution**: 
```bash
sudo supervisorctl status frontend
sudo supervisorctl restart frontend
```

### Issue: Backend API error
**Solution**:
```bash
curl http://localhost:8001/api/health
tail -50 /var/log/supervisor/backend.err.log
```

### Issue: Questions return generic answers
**Solution**: The mock LLM generator provides basic answers. For production:
1. Install Ollama: `curl https://ollama.ai/install.sh | sh`
2. Pull model: `ollama pull llama3:8b-instruct`
3. Update `backend/rag/generator.py` to use Ollama API

## \ud83c\udf93 Example Workflow

### Student Workflow

1. **Register as Student**
   - Email: `student@university.edu`
   - Role: student

2. **Browse Available Materials**
   - View uploaded documents in admin panel (read-only)

3. **Ask Questions**
   - "What topics are covered in this course?"
   - "Explain the merge sort algorithm"
   - "What are the properties of a binary search tree?"

4. **Download Answers**
   - Copy answer with citations
   - Use for study notes

### Professor Workflow

1. **Register as Professor**
   - Get admin privileges

2. **Upload Course Materials**
   - Lecture PDFs
   - Textbook chapters (DOCX)
   - Presentation slides (PPTX)
   - Course website URLs

3. **Test Coverage**
   - Ask sample questions
   - Verify citations are accurate
   - Check for gaps in knowledge base

4. **Monitor Usage**
   - View query statistics
   - Identify popular topics
   - Track student engagement

5. **Maintain Knowledge Base**
   - Add new materials throughout semester
   - Remove outdated content
   - Reset between semesters

## \ud83d\udcca Performance Tips

### Faster Uploads
- Upload multiple small files rather than one large file
- Text files (TXT) are fastest to process
- PDFs take longer due to parsing

### Better Answers
- Upload detailed, well-structured documents
- Include clear headings and sections
- Avoid scanned PDFs (text-based PDFs work best)

### Optimize Retrieval
- Set `K_RESULTS=8` in `.env` for good balance
- Increase for more comprehensive answers
- Decrease for faster responses

## \ud83d\udd10 Security Notes

**Current Setup**: Demo/Development Mode
- Default JWT secret (change in production)
- No rate limiting
- CORS allows all origins

**For Production**:
1. Change `JWT_SECRET_KEY` in `backend/.env`
2. Set specific `CORS_ORIGINS`
3. Enable HTTPS
4. Add rate limiting
5. Implement proper authentication
6. Regular backups

See `DEPLOYMENT.md` for full production setup guide.

## \ud83d\udce6 What's Included

- \u2705 FastAPI backend with RESTful API
- \u2705 Gradio chat interface
- \u2705 JWT authentication (professor/student roles)
- \u2705 Multi-format document parsing (PDF, DOCX, PPTX, TXT)
- \u2705 Website content ingestion
- \u2705 Hybrid retrieval (vector + BM25)
- \u2705 Citation system with source tracking
- \u2705 Usage analytics dashboard
- \u2705 ChromaDB vector store (no Docker needed)
- \u2705 Sample course materials

## \u2728 What's Next

- [ ] Integrate real LLM (Ollama/Llama3)
- [ ] Add PDF viewer with highlighted citations
- [ ] Batch upload for multiple files
- [ ] Export Q&A as study guide
- [ ] Advanced search filters
- [ ] Classroom sharing features
- [ ] Mobile-responsive UI
- [ ] RAG evaluation metrics

## \ud83d\udcac Get Help

- Check logs: `/var/log/supervisor/`
- API docs: http://localhost:8001/docs
- Run tests: `python tests/test_system.py`
- GitHub issues: <repository-url>

---

**Ready to build the future of education! \ud83c\udf93\ud83e\udd16**
