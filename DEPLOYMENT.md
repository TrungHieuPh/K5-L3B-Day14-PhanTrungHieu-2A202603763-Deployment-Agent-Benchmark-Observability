# Deployment Information

Không ghi giá trị thật của `AGENT_API_KEY` vào file này.

## Public URL
https://agent-api-production-4d66228d.up.railway.app

## Platform
Railway (cấu hình: `06-lab-complete/railway.toml`, build từ `06-lab-complete/Dockerfile`)

## Test Commands

### Health Check
```bash
curl https://agent-api-production-4d66228d.up.railway.app/health
# Verified: HTTP 200, {"status":"ok"}
```

### Readiness (Redis)
```bash
curl https://agent-api-production-4d66228d.up.railway.app/ready
# Expected: {"status":"ready","redis":"ok"}
```

### Không có API key → 401
```bash
curl -i -X POST https://agent-api-production-4d66228d.up.railway.app/ask \
  -H "Content-Type: application/json" \
  -d '{"user_id": "test", "question": "Hello"}'
# Expected: HTTP 401
```

### API Test (with authentication)
```bash
curl -X POST https://agent-api-production-4d66228d.up.railway.app/ask \
  -H "X-API-Key: YOUR_KEY" \
  -H "Content-Type: application/json" \
  -d '{"user_id": "test", "question": "Hello"}'
# Expected: HTTP 200
```

## Environment Variables Set
- `PORT` (Railway tự cấp)
- `REDIS_URL` (reference tới Redis của project Railway)
- `AGENT_API_KEY` (secret, đặt bằng `railway variables`)
- `ENVIRONMENT=production`
- `RATE_LIMIT_PER_MINUTE=10`
- `DAILY_BUDGET_USD=1.0`

## Screenshots
- [Deployment dashboard](screenshots/dashboard.png)
- [Service running](screenshots/running.png)
- [Test results](screenshots/test.png)
