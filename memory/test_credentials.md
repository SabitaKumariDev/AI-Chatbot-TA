# Test Credentials

## Test Accounts

| Role      | Email                      | Password          | Notes                              |
|-----------|----------------------------|-------------------|------------------------------------|
| professor | professor@classroom.edu    | ProfPass123!      | Seeded via seed.py at startup      |
| student   | testuser@classrag.io       | Test1234!         | Created via register endpoint      |
| rl_tester | rl_tester@classrag.io      | RLTest1234!       | Auto-registered by test_rate_limits.py |

## Professor Registration Code
- To register a new professor via the UI, use professor code: `classroom-rag-prof-2026`
- This code is set in `/app/backend/.env` as `PROFESSOR_CODE`

## How to get a token
```bash
API_URL=$(grep REACT_APP_BACKEND_URL /app/frontend/.env | cut -d '=' -f2)

# Professor token
TOKEN=$(curl -s -X POST "$API_URL/api/auth/login" \
  -H "Content-Type: application/json" \
  -d '{"email":"professor@classroom.edu","password":"ProfPass123!"}' | \
  python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])")

# Student token
TOKEN=$(curl -s -X POST "$API_URL/api/auth/login" \
  -H "Content-Type: application/json" \
  -d '{"email":"testuser@classrag.io","password":"Test1234!"}' | \
  python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])")
```

## Notes (P1b + P1 Rate Limiting)
- JWT tokens are persisted in localStorage (`classrag_token` + `classrag_user`)
- Conversations saved in MongoDB `conversations` + `messages` collections
- Courses scoped per professor (`instructor_id` field)
- **P1b**: Each course has its own ChromaDB collection `c_{course_id}` — vectors are fully isolated
- Queries WITHOUT a course_id return no results (fail-safe; no global scope)
- Professors can only query their own courses (403 for cross-user access)
- **P1 Rate Limits**: `rl:{auth|ask|ingest|jobs}:{ip:X.X.X.X|user:email@domain}` Redis keys
- Redis connection: redis://127.0.0.1:6379/0
- Clear rate limit: `redis-cli DEL rl:ask:user:professor@classroom.edu`
- Disable rate limits globally: set `RATE_LIMIT_ENABLED=false` in /app/backend/.env
- Rate limit test user: rl_tester@classrag.io / RLTest1234! (auto-registered by test suite)
