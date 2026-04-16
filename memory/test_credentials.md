# Test Credentials

## Test Accounts

| Role    | Email                      | Password   | Notes                        |
|---------|----------------------------|------------|------------------------------|
| student | testuser@classrag.io       | Test1234!  | Created via register endpoint |

## How to get a token
```bash
TOKEN=$(curl -s -X POST "$API_URL/api/auth/login" \
  -H "Content-Type: application/json" \
  -d '{"email":"testuser@classrag.io","password":"Test1234!"}' | \
  python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])")
```

## Notes
- JWT tokens are NOT persisted across page refreshes (stored only in React state).
- Auth enforcement on /api/ask and /api/ingest/* is still via user_email form field (P0 fix pending).
