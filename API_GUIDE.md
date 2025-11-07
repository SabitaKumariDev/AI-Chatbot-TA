# ClassroomRAG API Usage Guide

The ClassroomRAG backend is fully functional and can be accessed via REST API or integrated with any frontend.

## Base URL

```
http://localhost:8001/api
```

## API Documentation

Interactive API docs available at: **http://localhost:8001/docs**

## Quick Start Examples

### 1. Register a User

**Endpoint**: `POST /api/auth/register`

```bash
curl -X POST http://localhost:8001/api/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "email": "professor@university.edu",
    "password": "secure123",
    "full_name": "Dr. Jane Smith",
    "role": "professor"
  }'
```

**Response**:
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "token_type": "bearer",
  "user": {
    "id": "uuid-here",
    "email": "professor@university.edu",
    "full_name": "Dr. Jane Smith",
    "role": "professor"
  }
}
```

### 2. Login

**Endpoint**: `POST /api/auth/login`

```bash
curl -X POST http://localhost:8001/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{
    "email": "professor@university.edu",
    "password": "secure123"
  }'
```

### 3. Upload a Document

**Endpoint**: `POST /api/ingest/upload`

```bash
curl -X POST http://localhost:8001/api/ingest/upload \
  -F "file=@/app/sample_docs/data_structures.txt" \
  -F "user_email=professor@university.edu"
```

**Response**:
```json
{
  "message": "Successfully processed data_structures.txt",
  "chunks_created": 12,
  "processing_time_ms": 1250.42
}
```

### 4. Ingest from URL

**Endpoint**: `POST /api/ingest/web`

```bash
curl -X POST http://localhost:8001/api/ingest/web \
  -d "url=https://en.wikipedia.org/wiki/Binary_search_tree" \
  -d "user_email=professor@university.edu"
```

### 5. Ask a Question

**Endpoint**: `POST /api/ask`

```bash
curl -X POST http://localhost:8001/api/ask \
  -d "question=What is a binary search tree?" \
  -d "user_email=professor@university.edu" \
  -d "user_role=student"
```

**Response**:
```json
{
  "answer": "According to the materials (txt: data_structures.txt), A Binary Search Tree (BST) is a node-based binary tree with the following properties: Left subtree contains nodes with keys less than parent...",
  "citations": [
    {
      "source_type": "txt",
      "filename": "data_structures.txt",
      "url": null,
      "page_number": null,
      "section": null,
      "heading": null,
      "text_snippet": "A Binary Search Tree (BST) is a node-based binary tree..."
    }
  ],
  "sources_used": 3,
  "query_id": "uuid-here",
  "timestamp": "2025-11-07T20:55:00Z"
}
```

### 6. List Documents

**Endpoint**: `GET /api/admin/documents`

```bash
curl -X GET http://localhost:8001/api/admin/documents
```

### 7. View Statistics

**Endpoint**: `GET /api/admin/stats`

```bash
curl -X GET http://localhost:8001/api/admin/stats
```

**Response**:
```json
{
  "total_queries": 15,
  "queries_today": 5,
  "avg_latency_ms": 842.3,
  "not_found_rate": 6.67,
  "top_sources": [],
  "queries_by_day": []
}
```

### 8. Reset Knowledge Base

**Endpoint**: `POST /api/admin/reset`

```bash
curl -X POST http://localhost:8001/api/admin/reset \
  -d "user_email=professor@university.edu"
```

### 9. Health Check

**Endpoint**: `GET /api/health`

```bash
curl -X GET http://localhost:8001/api/health
```

**Response**:
```json
{
  "status": "healthy",
  "vector_store": {
    "total_points": 45,
    "vector_dimension": 384
  },
  "database": "connected"
}
```

## Complete Workflow Example

```bash
#!/bin/bash

API_URL="http://localhost:8001/api"

# 1. Register professor
echo "1. Registering professor..."
REGISTER_RESPONSE=$(curl -s -X POST $API_URL/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "email": "prof@example.com",
    "password": "test123",
    "full_name": "Dr. Smith",
    "role": "professor"
  }')

TOKEN=$(echo $REGISTER_RESPONSE | python3 -c "import sys, json; print(json.load(sys.stdin)['access_token'])")
EMAIL=$(echo $REGISTER_RESPONSE | python3 -c "import sys, json; print(json.load(sys.stdin)['user']['email'])")

echo "✅ Registered! Token: ${TOKEN:0:20}..."

# 2. Upload document
echo "\n2. Uploading document..."
curl -s -X POST $API_URL/ingest/upload \
  -F "file=@/app/sample_docs/data_structures.txt" \
  -F "user_email=$EMAIL"

echo "\n✅ Document uploaded!"

# 3. Wait for indexing
echo "\n3. Waiting for indexing..."
sleep 2

# 4. Ask question
echo "\n4. Asking question..."
ANSWER=$(curl -s -X POST $API_URL/ask \
  -d "question=What is a stack?" \
  -d "user_email=$EMAIL" \
  -d "user_role=professor")

echo "$ANSWER" | python3 -m json.tool

echo "\n✅ Complete!"
```

## Python SDK Example

```python
import requests

class ClassroomRAGClient:
    def __init__(self, base_url="http://localhost:8001/api"):
        self.base_url = base_url
        self.token = None
        self.user_email = None
    
    def register(self, email, password, full_name, role="student"):
        response = requests.post(
            f"{self.base_url}/auth/register",
            json={
                "email": email,
                "password": password,
                "full_name": full_name,
                "role": role
            }
        )
        data = response.json()
        self.token = data["access_token"]
        self.user_email = data["user"]["email"]
        return data
    
    def upload_document(self, file_path):
        with open(file_path, "rb") as f:
            files = {"file": f}
            data = {"user_email": self.user_email}
            response = requests.post(
                f"{self.base_url}/ingest/upload",
                files=files,
                data=data
            )
        return response.json()
    
    def ask_question(self, question):
        response = requests.post(
            f"{self.base_url}/ask",
            data={
                "question": question,
                "user_email": self.user_email,
                "user_role": "student"
            }
        )
        return response.json()
    
    def get_documents(self):
        response = requests.get(f"{self.base_url}/admin/documents")
        return response.json()

# Usage
client = ClassroomRAGClient()

# Register
client.register(
    email="student@uni.edu",
    password="test123",
    full_name="John Doe",
    role="student"
)

# Upload document
client.upload_document("/app/sample_docs/algorithms.txt")

# Ask question
result = client.ask_question("What is the time complexity of merge sort?")
print(f"Answer: {result['answer']}")
print(f"Citations: {len(result['citations'])}")
```

## JavaScript/TypeScript SDK Example

```javascript
class ClassroomRAGClient {
  constructor(baseURL = 'http://localhost:8001/api') {
    this.baseURL = baseURL;
    this.token = null;
    this.userEmail = null;
  }

  async register(email, password, fullName, role = 'student') {
    const response = await fetch(`${this.baseURL}/auth/register`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        email,
        password,
        full_name: fullName,
        role
      })
    });
    const data = await response.json();
    this.token = data.access_token;
    this.userEmail = data.user.email;
    return data;
  }

  async uploadDocument(file) {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('user_email', this.userEmail);

    const response = await fetch(`${this.baseURL}/ingest/upload`, {
      method: 'POST',
      body: formData
    });
    return await response.json();
  }

  async askQuestion(question) {
    const formData = new URLSearchParams();
    formData.append('question', question);
    formData.append('user_email', this.userEmail);
    formData.append('user_role', 'student');

    const response = await fetch(`${this.baseURL}/ask`, {
      method: 'POST',
      body: formData
    });
    return await response.json();
  }
}

// Usage
const client = new ClassroomRAGClient();

await client.register(
  'student@example.com',
  'password',
  'Jane Doe',
  'student'
);

await client.uploadDocument(fileInput.files[0]);

const result = await client.askQuestion('What is binary search?');
console.log('Answer:', result.answer);
console.log('Citations:', result.citations);
```

## Error Handling

All endpoints return appropriate HTTP status codes:

- `200`: Success
- `400`: Bad request (validation error)
- `401`: Unauthorized (authentication required)
- `403`: Forbidden (insufficient permissions)
- `404`: Not found
- `500`: Internal server error

**Error Response Format**:
```json
{
  "detail": "Error message here"
}
```

## Rate Limiting

Currently no rate limiting is implemented. For production, implement rate limiting at:
- 10 requests/minute for uploads
- 20 requests/minute for queries
- Unlimited for health checks

## Best Practices

1. **Always check health** before starting workflows
2. **Store tokens securely** (never in plain text)
3. **Validate file types** before uploading
4. **Handle errors gracefully** with try-catch
5. **Use proper HTTPS** in production
6. **Implement timeouts** for long operations
7. **Log requests** for debugging

## Next Steps

- Integrate with your React/Vue/Angular frontend
- Build a mobile app using the API
- Create a CLI tool for bulk operations
- Add WebSocket support for real-time updates
- Implement batch upload endpoints
- Add export functionality for Q&A sessions

---

**The backend is production-ready! Build amazing educational experiences! 🚀**
