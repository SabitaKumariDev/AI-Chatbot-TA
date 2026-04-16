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
- JWT tokens **are** now persisted across page refreshes via localStorage (`classrag_token` + `classrag_user` keys).
- Auth enforcement on /api/ask, /api/ask/stream, /api/ingest/*, /api/admin/* is **enforced via JWT** (Sprint 2 complete).
