"""
Shared MongoDB connection module.

Provides a lazy-initialized database instance and the `get_db` FastAPI
dependency.  Shared by server.py and auth.py to avoid circular imports.

The connection is initialized on first call to get_db() (not at import time),
which means load_dotenv() in server.py safely runs before os.environ is read.
"""
import os
from typing import Optional

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

_client: Optional[AsyncIOMotorClient] = None
_database: Optional[AsyncIOMotorDatabase] = None


def _init() -> None:
    """Initialize the MongoDB client once (lazy)."""
    global _client, _database
    if _client is None:
        _client = AsyncIOMotorClient(os.environ["MONGO_URL"])
        _database = _client[os.environ["DB_NAME"]]


async def get_db() -> AsyncIOMotorDatabase:
    """FastAPI dependency: return the shared database instance."""
    _init()
    return _database


async def close_db() -> None:
    """Close the MongoDB connection (called on app shutdown)."""
    global _client
    if _client is not None:
        _client.close()
        _client = None
