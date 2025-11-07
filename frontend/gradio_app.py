import gradio as gr
import requests
import os
from typing import List, Tuple, Optional
import json

# API Configuration
BACKEND_URL = os.environ.get('REACT_APP_BACKEND_URL', 'http://localhost:8001') + '/api'

# Global state for user session
current_user = {"email": None, "token": None, "role": None}

def login(email: str, password: str) -> Tuple[str, dict]:
    """Login user and return status message."""
    try:
        response = requests.post(
            f"{BACKEND_URL}/auth/login",
            json={"email": email, "password": password}
        )
        if response.status_code == 200:
            data = response.json()
            current_user["email"] = data["user"]["email"]
            current_user["token"] = data["access_token"]
            current_user["role"] = data["user"]["role"]
            return f"✅ Logged in as {data['user']['full_name']} ({data['user']['role']})", gr.update(visible=False)
        else:
            return f"❌ Login failed: {response.json().get('detail', 'Unknown error')}", gr.update(visible=True)
    except Exception as e:
        return f"❌ Error: {str(e)}", gr.update(visible=True)

def register(email: str, password: str, full_name: str, role: str) -> Tuple[str, dict]:
    """Register new user."""
    try:
        response = requests.post(
            f"{BACKEND_URL}/auth/register",
            json={"email": email, "password": password, "full_name": full_name, "role": role}
        )
        if response.status_code == 200:
            data = response.json()
            current_user["email"] = data["user"]["email"]
            current_user["token"] = data["access_token"]
            current_user["role"] = data["user"]["role"]
            return f"✅ Registered successfully! Welcome {full_name}", gr.update(visible=False)
        else:
            return f"❌ Registration failed: {response.json().get('detail', 'Unknown error')}", gr.update(visible=True)
    except Exception as e:
        return f"❌ Error: {str(e)}", gr.update(visible=True)

def upload_document(file) -> str:
    """Upload a document for processing."""
    if not current_user["email"]:
        return "❌ Please login first"
    
    try:
        if file is None:
            return "❌ No file selected"
        
        files = {"file": open(file.name, "rb")}
        data = {"user_email": current_user["email"]}
        
        response = requests.post(
            f"{BACKEND_URL}/ingest/upload",
            files=files,
            data=data
        )
        
        if response.status_code == 200:
            result = response.json()
            return f"✅ {result['message']}\n📦 Chunks created: {result['chunks_created']}\n⏱️ Processing time: {result['processing_time_ms']}ms"
        else:
            return f"❌ Upload failed: {response.json().get('detail', 'Unknown error')}"
    except Exception as e:
        return f"❌ Error: {str(e)}"

def ingest_url(url: str) -> str:
    """Ingest content from a URL."""
    if not current_user["email"]:
        return "❌ Please login first"
    
    try:
        response = requests.post(
            f"{BACKEND_URL}/ingest/web",
            data={"url": url, "user_email": current_user["email"]}
        )
        
        if response.status_code == 200:
            result = response.json()
            return f"✅ {result['message']}\n📦 Chunks created: {result['chunks_created']}\n⏱️ Processing time: {result['processing_time_ms']}ms"
        else:
            return f"❌ Ingestion failed: {response.json().get('detail', 'Unknown error')}"
    except Exception as e:
        return f"❌ Error: {str(e)}"

def ask_question(question: str, chat_history: List) -> Tuple[str, List]:
    """Ask a question and get an answer with citations."""
    if not current_user["email"]:
        return "", chat_history + [[question, "❌ Please login first"]]
    
    try:
        response = requests.post(
            f"{BACKEND_URL}/ask",
            data={
                "question": question,
                "user_email": current_user["email"],
                "user_role": current_user["role"]
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"}
        )
        
        if response.status_code == 200:
            result = response.json()
            answer = result["answer"]
            citations = result["citations"]
            
            # Format citations
            if citations:
                citation_text = "\n\n📚 **Citations:**\n"
                for idx, citation in enumerate(citations, 1):
                    cit_str = format_citation(citation)
                    citation_text += f"{idx}. {cit_str}\n"
                answer += citation_text
            
            chat_history.append([question, answer])
            return "", chat_history
        else:
            error_msg = f"❌ Query failed: {response.json().get('detail', 'Unknown error')}"
            chat_history.append([question, error_msg])
            return "", chat_history
    except Exception as e:
        error_msg = f"❌ Error: {str(e)}"
        chat_history.append([question, error_msg])
        return "", chat_history

def format_citation(citation: dict) -> str:
    """Format a citation for display."""
    source_type = citation["source_type"]
    
    if source_type == "pdf":
        page = f", p.{citation['page_number']}" if citation.get('page_number') else ""
        heading = f', "{citation["heading"]}"' if citation.get('heading') else ""
        return f"PDF: {citation['filename']}{page}{heading}"
    elif source_type == "web":
        return f"Web: {citation['url']}"
    elif source_type == "docx":
        section = f', "{citation["section"]}"' if citation.get('section') else ""
        return f"DOCX: {citation['filename']}{section}"
    elif source_type == "pptx":
        slide = f", slide {citation['page_number']}" if citation.get('page_number') else ""
        return f"PPTX: {citation['filename']}{slide}"
    else:
        return f"{source_type}: {citation.get('filename') or citation.get('url')}"

def reset_knowledge_base() -> str:
    """Reset the entire knowledge base (professor only)."""
    if not current_user["email"]:
        return "❌ Please login first"
    
    if current_user["role"] != "professor":
        return "❌ Only professors can reset the knowledge base"
    
    try:
        response = requests.post(
            f"{BACKEND_URL}/admin/reset",
            data={"user_email": current_user["email"]}
        )
        
        if response.status_code == 200:
            return "✅ Knowledge base reset successfully"
        else:
            return f"❌ Reset failed: {response.json().get('detail', 'Unknown error')}"
    except Exception as e:
        return f"❌ Error: {str(e)}"

def get_statistics() -> str:
    """Get usage statistics."""
    if not current_user["email"]:
        return "❌ Please login first"
    
    try:
        response = requests.get(f"{BACKEND_URL}/admin/stats")
        
        if response.status_code == 200:
            stats = response.json()
            return f"""
📊 **Usage Statistics**

• Total Queries: {stats['total_queries']}
• Queries Today: {stats['queries_today']}
• Average Latency: {stats['avg_latency_ms']}ms
• Not Found Rate: {stats['not_found_rate']}%
            """
        else:
            return f"❌ Failed to get statistics"
    except Exception as e:
        return f"❌ Error: {str(e)}"

def list_documents() -> str:
    """List all uploaded documents."""
    if not current_user["email"]:
        return "❌ Please login first"
    
    try:
        response = requests.get(f"{BACKEND_URL}/admin/documents")
        
        if response.status_code == 200:
            result = response.json()
            documents = result["documents"]
            
            if not documents:
                return "📄 No documents uploaded yet"
            
            doc_list = "📄 **Uploaded Documents:**\n\n"
            for doc in documents:
                doc_list += f"• {doc['filename']} ({doc['source_type']}) - {doc['total_chunks']} chunks\n"
            
            return doc_list
        else:
            return "❌ Failed to get documents"
    except Exception as e:
        return f"❌ Error: {str(e)}"

# Create Gradio interface
with gr.Blocks(title="ClassroomRAG - Free AI Chatbot", theme=gr.themes.Soft()) as demo:
    gr.Markdown("""
    # 🎓 ClassroomRAG - Free AI Chatbot for Professors & Students
    
    Upload course materials (PDF, DOCX, PPTX, TXT) or website URLs, then ask questions with cited answers!
    """)
    
    with gr.Row():
        with gr.Column(scale=1):
            # Authentication Section
            with gr.Group(visible=True) as auth_section:
                gr.Markdown("### 🔐 Login / Register")
                
                with gr.Tab("Login"):
                    login_email = gr.Textbox(label="Email", placeholder="your@email.com")
                    login_password = gr.Textbox(label="Password", type="password")
                    login_btn = gr.Button("Login", variant="primary")
                    login_status = gr.Textbox(label="Status", interactive=False)
                
                with gr.Tab("Register"):
                    reg_email = gr.Textbox(label="Email", placeholder="your@email.com")
                    reg_password = gr.Textbox(label="Password", type="password")
                    reg_name = gr.Textbox(label="Full Name", placeholder="John Doe")
                    reg_role = gr.Radio(["student", "professor"], label="Role", value="student")
                    reg_btn = gr.Button("Register", variant="primary")
                    reg_status = gr.Textbox(label="Status", interactive=False)
            
            # Ingestion Section
            gr.Markdown("### 📤 Upload Materials")
            file_upload = gr.File(label="Upload Document (PDF, DOCX, PPTX, TXT)", file_types=[".pdf", ".docx", ".pptx", ".txt"])
            upload_btn = gr.Button("Upload Document", variant="primary")
            upload_status = gr.Textbox(label="Upload Status", interactive=False)
            
            gr.Markdown("### 🌐 Add Website")
            url_input = gr.Textbox(label="Website URL", placeholder="https://example.com/article")
            url_btn = gr.Button("Ingest URL", variant="primary")
            url_status = gr.Textbox(label="URL Status", interactive=False)
            
            # Admin Section
            with gr.Accordion("⚙️ Admin Panel (Professor Only)", open=False):
                docs_btn = gr.Button("List Documents")
                docs_output = gr.Textbox(label="Documents", interactive=False, lines=8)
                
                stats_btn = gr.Button("View Statistics")
                stats_output = gr.Textbox(label="Statistics", interactive=False, lines=8)
                
                reset_btn = gr.Button("Reset Knowledge Base", variant="stop")
                reset_status = gr.Textbox(label="Reset Status", interactive=False)
        
        with gr.Column(scale=2):
            # Chat Section
            gr.Markdown("### 💬 Ask Questions")
            chatbot = gr.Chatbot(label="Chat History", height=500)
            question_input = gr.Textbox(
                label="Your Question",
                placeholder="Ask a question about the course materials...",
                lines=2
            )
            ask_btn = gr.Button("Ask Question", variant="primary")
            clear_btn = gr.Button("Clear Chat")
    
    # Event handlers
    login_btn.click(login, inputs=[login_email, login_password], outputs=[login_status, auth_section])
    reg_btn.click(register, inputs=[reg_email, reg_password, reg_name, reg_role], outputs=[reg_status, auth_section])
    
    upload_btn.click(upload_document, inputs=[file_upload], outputs=[upload_status])
    url_btn.click(ingest_url, inputs=[url_input], outputs=[url_status])
    
    ask_btn.click(ask_question, inputs=[question_input, chatbot], outputs=[question_input, chatbot])
    question_input.submit(ask_question, inputs=[question_input, chatbot], outputs=[question_input, chatbot])
    clear_btn.click(lambda: [], outputs=[chatbot])
    
    docs_btn.click(list_documents, outputs=[docs_output])
    stats_btn.click(get_statistics, outputs=[stats_output])
    reset_btn.click(reset_knowledge_base, outputs=[reset_status])
    
    gr.Markdown("""
    ---
    ### 📝 Instructions:
    1. **Login/Register** - Create an account as a student or professor
    2. **Upload Materials** - Upload course documents or add website URLs (professors)
    3. **Ask Questions** - Get answers grounded in course materials with citations
    4. **View Citations** - Each answer includes source references with page numbers
    
    ### 🔒 Notes:
    - Students can ask questions on uploaded materials
    - Professors can upload materials, reset the knowledge base, and view statistics
    - All answers are grounded only in uploaded materials
    - Citations show exact source location (PDF page, DOCX section, web URL)
    """)

if __name__ == "__main__":
    # Get backend URL from environment
    port = int(os.environ.get('GRADIO_PORT', 7860))
    demo.launch(server_name="0.0.0.0", server_port=port, share=False)
