import os
import time
from typing import Dict, List, Any
import requests
import streamlit as st

# Configuration
API_BASE_URL = os.getenv("API_BASE_URL", "http://api:8000")

def init_session_state():
    """Initialize session state variables."""
    if "messages" not in st.session_state:
        st.session_state.messages = []

def check_api_health() -> bool:
    """Check if the API is healthy."""
    try:
        response = requests.get(f"{API_BASE_URL}/health", timeout=5)
        return response.status_code == 200
    except:
        return False

def get_system_status() -> Dict[str, Any]:
    """Get system status from API."""
    try:
        response = requests.get(f"{API_BASE_URL}/status", timeout=10)
        if response.status_code == 200:
            return response.json()
        else:
            return {"error": f"API returned {response.status_code}"}
    except Exception as e:
        return {"error": str(e)}

def ingest_folder(course_tag: str = None) -> Dict[str, Any]:
    """Trigger folder ingestion."""
    try:
        payload = {"course_tag": course_tag} if course_tag else {}
        response = requests.post(f"{API_BASE_URL}/ingest/folder", json=payload, timeout=30)
        return response.json()
    except Exception as e:
        return {"error": str(e)}

def chat_with_bot(question: str, course_tag: str = None) -> Dict[str, Any]:
    """Send question to the bot."""
    try:
        payload = {"question": question, "course_tag": course_tag}
        response = requests.post(f"{API_BASE_URL}/chat", json=payload, timeout=60)
        return response.json()
    except Exception as e:
        return {"error": str(e)}

def main():
    """Main application."""
    st.set_page_config(
        page_title="Prof TA Bot",
        page_icon="🤖",
        layout="wide",
        initial_sidebar_state="expanded"
    )
    
    # Initialize session state
    init_session_state()
    
    # Sidebar
    with st.sidebar:
        st.header("📚 Prof TA Bot")
        
        # API Health Check
        if check_api_health():
            st.success("🟢 API Connected")
        else:
            st.error("🔴 API Disconnected")
            st.info("Make sure the API service is running on port 8000")
        
        # System Status
        with st.expander("📊 System Status"):
            status = get_system_status()
            if "error" in status:
                st.error(f"Error: {status['error']}")
            else:
                st.info(f"📄 Documents: {status.get('documents_indexed', 0)}")
                st.info(f"🤖 LLM: {status.get('llm_model', 'Unknown')}")
        
        st.divider()
        
        # Course Configuration
        st.subheader("🏫 Course Settings")
        course_tag = st.text_input(
            "Course Tag (optional)",
            placeholder="e.g., CS101, MATH205"
        )
        
        st.divider()
        
        # PDF Ingestion
        st.subheader("📄 Ingest PDFs")
        st.info("Upload PDFs to the `/data` folder, then click below:")
        
        if st.button("🔄 Process PDFs", use_container_width=True):
            with st.spinner("Processing PDFs..."):
                result = ingest_folder(course_tag if course_tag.strip() else None)
                if "error" in result:
                    st.error(f"Error: {result['error']}")
                else:
                    st.success(f"✅ Processing {len(result.get('files', []))} files")
        
        st.divider()
        
        # Clear Chat
        if st.button("🗑️ Clear Chat", use_container_width=True):
            st.session_state.messages = []
            st.rerun()
    
    # Main chat area
    st.header("💬 Ask Your TA")
    
    # Display messages
    for message in st.session_state.messages:
        role, content = message
        with st.chat_message(role):
            st.write(content)
    
    # Chat input (this MUST be at the top level, outside any containers)
    if prompt := st.chat_input("Ask a question about your course materials..."):
        # Add user message
        st.session_state.messages.append(("user", prompt))
        with st.chat_message("user"):
            st.write(prompt)
        
        # Get bot response
        with st.chat_message("assistant"):
            with st.spinner("Thinking..."):
                response = chat_with_bot(prompt, course_tag if course_tag and course_tag.strip() else None)
            
            if "error" in response:
                answer = f"❌ Error: {response['error']}"
            else:
                answer = response.get("answer", "No answer provided")
                if "latency" in response:
                    answer += f"\n\n*({response['latency']:.2f}s)*"
            
            st.write(answer)
        
        # Add bot response
        st.session_state.messages.append(("assistant", answer))
        st.rerun()

if __name__ == "__main__":
    main()