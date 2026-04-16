"""
pytest configuration shared by all test modules.
Sets up sys.path, and a session-scoped event loop so motor connections
remain valid across the full test run.
"""
import sys
import os
import asyncio
import pytest

# Add backend root to path so imports like `from rag.generator import ...` work.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


@pytest.fixture(scope="session")
def event_loop():
    """Provide a single event loop for the entire pytest session.

    This prevents 'Event loop is closed' errors with motor (AsyncIOMotorClient)
    when multiple async tests run sequentially.
    """
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    yield loop
    loop.close()
