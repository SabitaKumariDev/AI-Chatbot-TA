"""
Test suite for enrollment and access control features.
Tests student enrollment, course access enforcement, and professor management capabilities.
"""
import pytest
from httpx import AsyncClient


class TestEnrollmentManagement:
    """Test enrollment CRUD operations"""
    
    @pytest.mark.asyncio
    async def test_professor_can_enroll_student(self, client: AsyncClient, prof_headers, student_headers, test_course):
        """Professor can enroll a student in their course"""
        # Get student email
        resp = await client.get("/api/auth/me", headers=student_headers)
        student_email = resp.json()["email"]
        
        # Enroll student
        resp = await client.post(
            f"/api/courses/{test_course['id']}/enroll",
            headers=prof_headers,
            data={"student_email": student_email}
        )
        assert resp.status_code == 200
        assert "enrolled successfully" in resp.json()["message"].lower()
    
    @pytest.mark.asyncio
    async def test_cannot_enroll_duplicate(self, client: AsyncClient, prof_headers, student_headers, test_course):
        """Cannot enroll the same student twice"""
        resp = await client.get("/api/auth/me", headers=student_headers)
        student_email = resp.json()["email"]
        
        # First enrollment
        await client.post(
            f"/api/courses/{test_course['id']}/enroll",
            headers=prof_headers,
            data={"student_email": student_email}
        )
        
        # Duplicate enrollment
        resp = await client.post(
            f"/api/courses/{test_course['id']}/enroll",
            headers=prof_headers,
            data={"student_email": student_email}
        )
        assert resp.status_code == 400
        assert "already enrolled" in resp.json()["detail"].lower()
    
    @pytest.mark.asyncio
    async def test_cannot_enroll_nonexistent_student(self, client: AsyncClient, prof_headers, test_course):
        """Cannot enroll a student that doesn't exist"""
        resp = await client.post(
            f"/api/courses/{test_course['id']}/enroll",
            headers=prof_headers,
            data={"student_email": "nonexistent@test.com"}
        )
        assert resp.status_code == 404
        assert "not found" in resp.json()["detail"].lower()
    
    @pytest.mark.asyncio
    async def test_professor_can_unenroll_student(self, client: AsyncClient, prof_headers, student_headers, test_course):
        """Professor can remove a student from their course"""
        resp = await client.get("/api/auth/me", headers=student_headers)
        student_email = resp.json()["email"]
        
        # Enroll first
        await client.post(
            f"/api/courses/{test_course['id']}/enroll",
            headers=prof_headers,
            data={"student_email": student_email}
        )
        
        # Unenroll
        resp = await client.delete(
            f"/api/courses/{test_course['id']}/enroll/{student_email}",
            headers=prof_headers
        )
        assert resp.status_code == 200
        assert "removed" in resp.json()["message"].lower()
    
    @pytest.mark.asyncio
    async def test_list_enrolled_students(self, client: AsyncClient, prof_headers, student_headers, test_course):
        """Professor can list all enrolled students"""
        resp = await client.get("/api/auth/me", headers=student_headers)
        student_email = resp.json()["email"]
        
        # Enroll student
        await client.post(
            f"/api/courses/{test_course['id']}/enroll",
            headers=prof_headers,
            data={"student_email": student_email}
        )
        
        # List students
        resp = await client.get(
            f"/api/courses/{test_course['id']}/students",
            headers=prof_headers
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 1
        assert data["students"][0]["email"] == student_email
    
    @pytest.mark.asyncio
    async def test_student_cannot_enroll_others(self, client: AsyncClient, student_headers, test_course):
        """Students cannot enroll other students"""
        resp = await client.post(
            f"/api/courses/{test_course['id']}/enroll",
            headers=student_headers,
            data={"student_email": "another@test.com"}
        )
        assert resp.status_code == 403


class TestCourseAccessControl:
    """Test enrollment-based access control"""
    
    @pytest.mark.asyncio
    async def test_student_sees_only_enrolled_courses(self, client: AsyncClient, prof_headers, student_headers, test_course):
        """Students only see courses they are enrolled in"""
        # Create second course
        resp = await client.post(
            "/api/courses",
            headers=prof_headers,
            data={"name": "Course 2", "code": "CS102", "description": ""}
        )
        # Just verify it was created (we don't need the ID)
        assert resp.status_code == 200
        
        # Get student email
        resp = await client.get("/api/auth/me", headers=student_headers)
        student_email = resp.json()["email"]
        
        # Enroll in first course only
        await client.post(
            f"/api/courses/{test_course['id']}/enroll",
            headers=prof_headers,
            data={"student_email": student_email}
        )
        
        # List courses as student
        resp = await client.get("/api/courses", headers=student_headers)
        assert resp.status_code == 200
        courses = resp.json()["courses"]
        assert len(courses) == 1
        assert courses[0]["id"] == test_course["id"]
    
    @pytest.mark.asyncio
    async def test_student_cannot_query_non_enrolled_course(self, client: AsyncClient, prof_headers, student_headers, test_course):
        """Students cannot ask questions in courses they're not enrolled in"""
        resp = await client.post(
            "/api/ask",
            headers=student_headers,
            data={
                "question": "Test question",
                "course_id": test_course["id"]
            }
        )
        assert resp.status_code == 403
        assert "not enrolled" in resp.json()["detail"].lower()
    
    @pytest.mark.asyncio
    async def test_student_can_query_enrolled_course(self, client: AsyncClient, prof_headers, student_headers, test_course):
        """Students can ask questions in enrolled courses"""
        # Get student email and enroll
        resp = await client.get("/api/auth/me", headers=student_headers)
        student_email = resp.json()["email"]
        await client.post(
            f"/api/courses/{test_course['id']}/enroll",
            headers=prof_headers,
            data={"student_email": student_email}
        )
        
        # Query enrolled course
        resp = await client.post(
            "/api/ask",
            headers=student_headers,
            data={
                "question": "Test question",
                "course_id": test_course["id"]
            }
        )
        # Should succeed (may have no results but no access error)
        assert resp.status_code == 200
    
    @pytest.mark.asyncio
    async def test_professor_cannot_access_other_professors_course(self, client: AsyncClient, prof_headers):
        """Professors cannot access courses they don't own"""
        # Create second professor
        resp = await client.post(
            "/api/auth/register",
            json={
                "email": "prof2@test.edu",
                "password": "TestPass123!",
                "full_name": "Professor Two",
                "professor_code": "test_prof_code"
            }
        )
        prof2_token = resp.json()["access_token"]
        prof2_headers = {"Authorization": f"Bearer {prof2_token}"}
        
        # Prof1 creates a course
        resp = await client.post(
            "/api/courses",
            headers=prof_headers,
            data={"name": "Prof1 Course", "code": "PROF1", "description": ""}
        )
        course1_id = resp.json()["id"]
        
        # Prof2 tries to access Prof1's course
        resp = await client.get(
            f"/api/courses/{course1_id}/students",
            headers=prof2_headers
        )
        assert resp.status_code == 404  # or 403
    
    @pytest.mark.asyncio
    async def test_student_cannot_upload_to_any_course(self, client: AsyncClient, prof_headers, student_headers, test_course):
        """Students cannot upload documents even to enrolled courses"""
        # Get student email and enroll
        resp = await client.get("/api/auth/me", headers=student_headers)
        student_email = resp.json()["email"]
        await client.post(
            f"/api/courses/{test_course['id']}/enroll",
            headers=prof_headers,
            data={"student_email": student_email}
        )
        
        # Try to upload
        resp = await client.post(
            "/api/ingest/web",
            headers=student_headers,
            data={
                "url": "https://example.com",
                "course_id": test_course["id"]
            }
        )
        assert resp.status_code == 403
        assert "only professors" in resp.json()["detail"].lower()


class TestEnrollmentPersistence:
    """Test enrollment data persistence and cleanup"""
    
    @pytest.mark.asyncio
    async def test_deleting_course_removes_enrollments(self, client: AsyncClient, prof_headers, student_headers, test_course):
        """Deleting a course also deletes all its enrollments"""
        # Get student email and enroll
        resp = await client.get("/api/auth/me", headers=student_headers)
        student_email = resp.json()["email"]
        await client.post(
            f"/api/courses/{test_course['id']}/enroll",
            headers=prof_headers,
            data={"student_email": student_email}
        )
        
        # Verify enrollment exists
        resp = await client.get(
            f"/api/courses/{test_course['id']}/students",
            headers=prof_headers
        )
        assert resp.json()["total"] == 1
        
        # Delete course
        await client.delete(
            f"/api/courses/{test_course['id']}",
            headers=prof_headers
        )
        
        # Verify student no longer sees the course
        resp = await client.get("/api/courses", headers=student_headers)
        assert len(resp.json()["courses"]) == 0


# Fixtures

@pytest.fixture
async def test_course(client: AsyncClient, prof_headers):
    """Create a test course"""
    resp = await client.post(
        "/api/courses",
        headers=prof_headers,
        data={"name": "Test Course", "code": "TEST101", "description": "A test course"}
    )
    return resp.json()


@pytest.fixture
async def prof_headers(client: AsyncClient):
    """Get professor auth headers"""
    # Register professor
    resp = await client.post(
        "/api/auth/register",
        json={
            "email": "prof@test.edu",
            "password": "TestPass123!",
            "full_name": "Test Professor",
            "professor_code": "test_prof_code"
        }
    )
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def student_headers(client: AsyncClient):
    """Get student auth headers"""
    # Register student
    resp = await client.post(
        "/api/auth/register",
        json={
            "email": "student@test.edu",
            "password": "TestPass123!",
            "full_name": "Test Student"
        }
    )
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
