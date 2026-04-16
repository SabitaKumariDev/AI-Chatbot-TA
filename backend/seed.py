#!/usr/bin/env python3
"""
Seed script: create a default professor account.

Usage:
    cd backend
    python seed.py

Reads credentials from .env:
    PROFESSOR_EMAIL    (default: professor@classroom.edu)
    PROFESSOR_PASSWORD (default: ProfPass123!)
    PROFESSOR_NAME     (default: Dr. Jane Smith)
"""
import asyncio
import os
from pathlib import Path
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")

async def main():
    from motor.motor_asyncio import AsyncIOMotorClient
    from auth import create_user
    from models import UserCreate

    client = AsyncIOMotorClient(os.environ["MONGO_URL"])
    db = client[os.environ["DB_NAME"]]

    email    = os.environ.get("PROFESSOR_EMAIL", "professor@classroom.edu")
    password = os.environ.get("PROFESSOR_PASSWORD", "ProfPass123!")
    name     = os.environ.get("PROFESSOR_NAME", "Dr. Jane Smith")

    existing = await db.users.find_one({"email": email})
    if existing:
        print(f"[seed] Professor already exists: {email}")
        client.close()
        return

    user_create = UserCreate(email=email, full_name=name, password=password, role="professor")
    user = await create_user(db, user_create)
    print(f"[seed] Professor created: {user.email}  role={user.role}")
    client.close()


if __name__ == "__main__":
    asyncio.run(main())
