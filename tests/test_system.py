"""
System integration tests for ClassroomRAG
"""
import requests
import time
import os

BASE_URL = "http://localhost:8001/api"

def test_health_check():
    """Test health endpoint"""
    response = requests.get(f"{BASE_URL}/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    print("✅ Health check passed")

def test_user_registration():
    """Test user registration"""
    user_data = {
        "email": f"test_{int(time.time())}@example.com",
        "password": "test123",
        "full_name": "Test User",
        "role": "student"
    }
    
    response = requests.post(f"{BASE_URL}/auth/register", json=user_data)
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert data["user"]["email"] == user_data["email"]
    print(f"✅ User registration passed - Token: {data['access_token'][:20]}...")
    return data

def test_document_upload(auth_data):
    """Test document upload (requires a sample file)"""
    # Create a sample text file
    sample_text = """
    Binary Search Trees

    A binary search tree (BST) is a node-based binary tree data structure that has the following properties:
    - The left subtree of a node contains only nodes with keys less than the node's key.
    - The right subtree of a node contains only nodes with keys greater than the node's key.
    - Both the left and right subtrees must also be binary search trees.

    Time Complexity:
    - Search: O(log n) average, O(n) worst case
    - Insert: O(log n) average, O(n) worst case
    - Delete: O(log n) average, O(n) worst case
    """
    
    with open("/tmp/test_document.txt", "w") as f:
        f.write(sample_text)
    
    files = {"file": open("/tmp/test_document.txt", "rb")}
    data = {"user_email": auth_data["user"]["email"]}
    
    response = requests.post(f"{BASE_URL}/ingest/upload", files=files, data=data)
    assert response.status_code == 200
    result = response.json()
    assert "chunks_created" in result
    print(f"✅ Document upload passed - {result['chunks_created']} chunks created")
    
    # Clean up
    os.remove("/tmp/test_document.txt")

def test_ask_question(auth_data):
    """Test asking a question"""
    # Wait a bit for indexing
    time.sleep(2)
    
    data = {
        "question": "What is a binary search tree?",
        "user_email": auth_data["user"]["email"],
        "user_role": auth_data["user"]["role"]
    }
    
    response = requests.post(f"{BASE_URL}/ask", data=data)
    assert response.status_code == 200
    result = response.json()
    assert "answer" in result
    assert "citations" in result
    print(f"✅ Question answered - Answer length: {len(result['answer'])} chars")
    print(f"   Answer preview: {result['answer'][:100]}...")
    print(f"   Citations: {len(result['citations'])}")

def test_statistics():
    """Test statistics endpoint"""
    response = requests.get(f"{BASE_URL}/admin/stats")
    assert response.status_code == 200
    data = response.json()
    assert "total_queries" in data
    assert "queries_today" in data
    print(f"✅ Statistics retrieved - Total queries: {data['total_queries']}")

def test_list_documents():
    """Test list documents endpoint"""
    response = requests.get(f"{BASE_URL}/admin/documents")
    assert response.status_code == 200
    data = response.json()
    assert "documents" in data
    print(f"✅ Documents listed - Total: {len(data['documents'])}")

if __name__ == "__main__":
    print("\n" + "="*60)
    print("ClassroomRAG System Tests")
    print("="*60 + "\n")
    
    try:
        # Run tests
        test_health_check()
        auth_data = test_user_registration()
        test_document_upload(auth_data)
        test_ask_question(auth_data)
        test_statistics()
        test_list_documents()
        
        print("\n" + "="*60)
        print("✅ All tests passed!")
        print("="*60 + "\n")
        
    except AssertionError as e:
        print(f"\n❌ Test failed: {str(e)}\n")
    except Exception as e:
        print(f"\n❌ Error: {str(e)}\n")
