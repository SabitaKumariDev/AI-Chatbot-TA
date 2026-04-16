"""
pytest configuration shared by all test modules.
Sets up sys.path so tests can import backend modules without installation.
"""
import sys
import os

# Add backend root to path so imports like `from rag.generator import ...` work.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
