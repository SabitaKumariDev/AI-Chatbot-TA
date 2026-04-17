"""
Migration script to auto-enroll existing students in all courses.
This is a one-time helper script to handle existing data before enrollment system was implemented.

Usage:
    python migrate_enrollments.py
"""
import asyncio
import os
from datetime import datetime, timezone
from pathlib import Path
from motor.motor_asyncio import AsyncIOMotorClient
from dotenv import load_dotenv

# Load environment variables
ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

MONGO_URL = os.environ.get('MONGO_URL')
DB_NAME = os.environ.get('DB_NAME', 'classroomrag')


async def migrate_enrollments():
    """Auto-enroll all existing students in all existing courses."""
    print(f"Connecting to MongoDB: {DB_NAME}")
    client = AsyncIOMotorClient(MONGO_URL)
    db = client[DB_NAME]
    
    try:
        # Get all students
        students = await db.users.find({"role": "student"}, {"_id": 0, "email": 1}).to_list(1000)
        print(f"Found {len(students)} students")
        
        # Get all courses
        courses = await db.courses.find({}, {"_id": 0, "id": 1, "name": 1, "instructor_id": 1}).to_list(1000)
        print(f"Found {len(courses)} courses")
        
        if not students or not courses:
            print("No students or courses found. Nothing to migrate.")
            return
        
        # Check existing enrollments
        existing_count = await db.enrollments.count_documents({})
        print(f"Existing enrollments: {existing_count}")
        
        # Create enrollments for all student-course combinations
        enrollments = []
        for student in students:
            for course in courses:
                # Check if already enrolled
                existing = await db.enrollments.find_one({
                    "student_email": student["email"],
                    "course_id": course["id"]
                })
                if not existing:
                    enrollments.append({
                        "id": f"enroll_{student['email']}_{course['id']}",
                        "student_email": student["email"],
                        "course_id": course["id"],
                        "enrolled_at": datetime.now(timezone.utc).isoformat(),
                        "enrolled_by": course["instructor_id"],  # Auto-enrolled by system
                    })
        
        if enrollments:
            result = await db.enrollments.insert_many(enrollments)
            print(f"✅ Created {len(result.inserted_ids)} new enrollments")
        else:
            print("All students already enrolled in all courses")
        
        # Show summary
        total_enrollments = await db.enrollments.count_documents({})
        print("\nMigration complete!")
        print("Total enrollments in database:", total_enrollments)
        
    except Exception as e:
        print(f"❌ Error: {e}")
    finally:
        client.close()


if __name__ == "__main__":
    print("=" * 60)
    print("Enrollment Migration Script")
    print("=" * 60)
    print("\nThis will auto-enroll ALL students in ALL courses.")
    print("This is intended as a one-time migration for existing data.\n")
    
    response = input("Continue? (yes/no): ")
    if response.lower() in ('yes', 'y'):
        asyncio.run(migrate_enrollments())
    else:
        print("Migration cancelled.")
