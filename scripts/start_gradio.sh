#!/bin/bash
set -e

# Set environment variables
export REACT_APP_BACKEND_URL="http://localhost:8001"
export GRADIO_PORT="7860"

cd /app/frontend

# Start Gradio app with virtual environment python
/root/.venv/bin/python3 gradio_app.py
