# Day 14 Lab - Mission Answers

## Part 1: Localhost vs Production

### Exercise 1.1: Anti-patterns found
1. API key và database URL được hardcode trong source; nếu push repo sẽ lộ thông tin nhạy cảm.
2. `DEBUG = True` và cấu hình khác nằm cố định trong code, không tách theo môi trường.
3. Ghi log bằng `print()` và còn in cả API key.
4. Không có `/health`, nên nền tảng không có endpoint liveness để theo dõi process.
5. Port `8000` và host `localhost` bị hardcode; container/cloud cần bind `0.0.0.0` và đọc `PORT`.
6. Bật `reload=True`, phù hợp phát triển nhưng không phù hợp production.
7. Không có lifecycle/shutdown handling để hoàn tất request đang xử lý trước khi dừng.

### Exercise 1.2: Kết quả gọi bản develop

Endpoint của bản develop nhận `question` dưới dạng query parameter:

```bash
curl -X POST "http://localhost:8000/ask?question=Hello"
```

Theo code, request hợp lệ trả HTTP 200 và JSON có trường `answer` (nội dung mock thay đổi theo câu hỏi). Bản này chạy được nhưng không nên deploy nguyên trạng vì các anti-pattern ở trên.

### Exercise 1.3: Comparison table
| Feature | Develop | Production | Why Important? |
|---------|---------|------------|----------------|
| Config | Giá trị hardcode trong `app.py` | Đọc từ settings/environment variables | Có thể đổi config theo môi trường mà không sửa source. |
| Secrets | Key/DB URL nằm trong source và có thể bị log | Lấy từ environment; không nên ghi secret vào log/repo | Giảm nguy cơ lộ credential. |
| Network/port | `localhost:8000` cố định | Bind `0.0.0.0`, port từ `PORT` | Container/cloud có thể route traffic vào app và cấp port động. |
| Logging | `print()`; có thể in key | Log có cấu trúc, không ghi secret | Dễ truy vấn tập trung và tránh làm lộ thông tin. |
| Health | Không có endpoint health | Có `/health` và `/ready` | Nền tảng phân biệt process còn sống với instance sẵn sàng nhận traffic. |
| Shutdown | Không xử lý lifecycle | Lifespan quản lý startup/shutdown; Uvicorn chờ request đang chạy | Giảm nguy cơ cắt ngang request khi deploy/restart. |
| Debug/reload | `DEBUG=True`, `reload=True` | Debug/reload phụ thuộc cấu hình, tắt ở production | Tránh chế độ phát triển gây rủi ro hoặc tiêu tốn tài nguyên trên production. |

## Part 2: Docker

### Exercise 2.1: Dockerfile questions
1. Base image là `python:3.11` (bản đầy đủ, không phải slim).
2. Working directory trong container là `/app`.
3. Copy `requirements.txt` và cài dependencies trước khi copy source để thay đổi code không làm mất cache của layer cài package.
4. `CMD` đặt lệnh mặc định và có thể bị thay thế khi `docker run`; `ENTRYPOINT` định nghĩa executable chính, còn `CMD` thường cung cấp tham số mặc định cho nó. Dockerfile develop dùng `CMD`.

### Exercise 2.2: Build, run và gọi container

Sau khi build theo lệnh trong `02-docker/README.md`, container develop map cổng host `8000` tới cổng container `8000`. Endpoint `/health` trả HTTP 200; `POST /ask?question=...` trả JSON có `answer`. Bản production nhận JSON body cho `/ask` và có thể được gọi qua Nginx bằng `POST http://localhost/ask`.

### Exercise 2.3: Image size comparison

Tài liệu bài lab đưa số tham khảo xấp xỉ; kích thước chính xác cần lấy từ `docker images` sau khi build trên máy chạy bài:

- Develop (single-stage, `python:3.11`): khoảng **800 MB**.
- Production (multi-stage, `python:3.11-slim`): khoảng **160 MB**.
- Chênh lệch tham khảo: production nhỏ hơn khoảng **80%** so với develop.

### Exercise 2.4: Compose stack và kiểm tra qua Nginx

```text
Client
  │ HTTP :80
  ▼
Nginx (reverse proxy / rate limit)
  │
  ▼
Agent (FastAPI :8000)
  ├── Redis   (session/cache)
  └── Qdrant  (vector database cho RAG)
```

Compose khởi động agent, Redis, Qdrant và Nginx trên network nội bộ; Redis và Qdrant có health check, agent đợi hai dependency healthy. Kết quả mong đợi khi stack đã healthy: `GET http://localhost/health` trả HTTP 200; `POST http://localhost/ask` với JSON `{"question":"Explain microservices"}` trả câu trả lời mock. Chưa có log/ảnh output Nginx riêng được cung cấp trong lần chạy này.

## Part 3: Cloud Deployment

### Exercise 3.1: Railway deployment
- Public URL: [https://agent-api-production-4d66228d.up.railway.app](https://agent-api-production-4d66228d.up.railway.app)
- Health check: `GET /health` trả HTTP 200 với `{"status":"ok"}`.
- Screenshot: [ailway-health.png](screenshots/ailway-health.png) (ảnh health check trong browser).

### So sánh `railway.toml` và `render.yaml` (06-lab-complete)

| Khía cạnh | `railway.toml` | `render.yaml` (Blueprint) |
|---|---|---|
| Phạm vi | Cấu hình **một service**: cách build (`builder = "DOCKERFILE"`) và cách chạy (`healthcheckPath`, restart policy). | **Hạ tầng dạng code cho cả stack**: khai báo cả web service lẫn Redis (`type: keyvalue`) trong một file. |
| Vị trí / đường dẫn | Đặt trong thư mục service (`06-lab-complete/`), `dockerfilePath = "Dockerfile"` tính từ thư mục đó. | Render đọc Blueprint ở **gốc repo**, nên `dockerfilePath: ./06-lab-complete/Dockerfile` và `dockerContext: ./06-lab-complete` tính từ gốc. |
| Biến môi trường & secret | Không ghi trong file; đặt bằng `railway variables set ...` hoặc Dashboard. | Khai báo ngay trong file: giá trị thường (`ENVIRONMENT`, `RATE_LIMIT_PER_MINUTE`), secret dùng `generateValue: true` (Render tự sinh `AGENT_API_KEY`, không lộ giá trị trong repo). |
| Redis | Thêm Redis plugin trong project Railway rồi trỏ `REDIS_URL` tới nó (reference variable). | `REDIS_URL` lấy tự động qua `fromService` → `connectionString` của `day14-redis`. |
| Restart | Có `restartPolicyType = "ON_FAILURE"`, `restartPolicyMaxRetries = 3`. | Render tự restart service khi health check fail, không cần khai báo. |

**Vì sao khác nhau:** Railway coi mỗi service là một đơn vị độc lập, phần "nối dây" (biến, plugin Redis) làm qua CLI/Dashboard; file chỉ nói *build và chạy thế nào*. Render Blueprint theo hướng IaC: toàn bộ tài nguyên và quan hệ giữa chúng nằm trong một file, tạo lại cả stack chỉ bằng một lần "New Blueprint". Điểm chung: cả hai đều build từ cùng một `Dockerfile`, health check `/health`, và `PORT` do nền tảng cấp (Dockerfile đọc `${PORT:-8000}`).

### Exercise 3.3: Pipeline Cloud Run (`03-cloud-deployment/production-cloud-run/`)

`cloudbuild.yaml` là pipeline CI/CD chạy tuần tự nhờ `waitFor`: (1) **test** — cài requirements và chạy `pytest` trong `python:3.11-slim`, test fail thì dừng luôn không deploy; (2) **build** image Docker, gắn 2 tag `:$COMMIT_SHA` và `:latest`, dùng `--cache-from` lấy layer cache từ bản `latest`; (3) **push** cả hai tag lên Container Registry; (4) **deploy** lên Cloud Run bằng `gcloud run deploy` với image đúng `$COMMIT_SHA` (truy vết được bản nào đang chạy, rollback dễ), region `asia-southeast1`, min 1 / max 10 instance, 512Mi, secret `OPENAI_API_KEY` lấy từ Secret Manager. `service.yaml` mô tả cùng service dưới dạng Knative IaC: `containerConcurrency: 80` (80 request đồng thời/instance), `minScale: 1` tránh cold start, liveness probe `/health`, startup probe `/ready`, secret qua `secretKeyRef` thay vì hardcode.

## Part 4: API Security

### Exercise 4.1-4.3: Test results

Đối chiếu `04-api-gateway/production/`: đăng nhập bằng `POST /auth/token` với demo user `student` / `demo123`, rồi gửi JWT dưới dạng `Authorization: Bearer <TOKEN>` khi gọi `/ask`. Token hết hạn sau 60 phút.

| Trường hợp | Kết quả theo implementation |
|---|---|
| Gọi `/ask` không có token | HTTP 401, cần gửi Bearer token. |
| Gọi `/ask` với token hợp lệ | HTTP 200, JSON gồm `question`, `answer`, `usage`. |
| Gọi vượt rate limit của user | HTTP 429; user thường tối đa 10 request/60 giây, admin tối đa 100 request/60 giây; response có `Retry-After`. |
| JWT sai chữ ký/không hợp lệ | HTTP 403; token thiếu hoặc hết hạn trả HTTP 401. |

Các dòng trên mô tả kết quả mong đợi theo code; chưa có raw output `curl -i` từ lần chạy cá nhân để đính kèm. Khi nộp, có thể chạy lệnh sau và chỉ dán status/header/body, không dán token thật:

```bash
curl -i -X POST http://localhost:8000/auth/token \
  -H "Content-Type: application/json" \
  -d '{"username":"student","password":"demo123"}'
# Dùng access_token nhận được cho POST /ask; gửi lặp quá 10 lần trong 60 giây để thấy 429.
```

### Exercise 4.4: Cost guard implementation

`cost_guard.py` kiểm tra budget trước khi gọi mock LLM. Ngân sách dự kiến là **$1/ngày cho mỗi user** và **$10/ngày toàn hệ thống**; khi user vượt ngân sách sẽ trả HTTP 402, còn khi chạm global budget sẽ chặn request và trả HTTP 503. Sau khi xử lý, code ước tính token và cộng chi phí theo giá input/output; cảnh báo được ghi khi user dùng ít nhất 80% ngân sách.

Lưu ý: ví dụ API Gateway này giữ usage trong bộ nhớ của process, nên không phải giải pháp bền vững khi restart hoặc scale nhiều instance. Per-user usage được tạo lại theo ngày, nhưng biến đếm global hiện không reset theo ngày; đây là điểm cần sửa nếu dùng thật. Bản Part 6 mới lưu rate-limit/cost state dùng chung qua Redis.

## Part 5: Scaling & Reliability

### Exercise 5.1-5.5: Implementation notes

- **5.1 Health/readiness:** `/health` báo tình trạng process; `/ready` kiểm tra instance có thể nhận traffic không. Trong `05-scaling-reliability/production/app.py`, khi Redis được kết nối thì `/ready` ping Redis và trả 503 nếu dependency không còn sẵn sàng.
- **5.2 Graceful shutdown:** bản develop dùng FastAPI lifespan, đánh dấu instance không ready khi shutdown, theo dõi request đang xử lý và chờ tối đa 30 giây. Uvicorn xử lý SIGTERM và hoàn tất request trước khi thoát bình thường.
- **5.3 Stateless:** production lưu session/history trong Redis thay vì chỉ lưu trong RAM. Nhờ vậy request tiếp theo có thể được instance khác xử lý; Redis key có TTL mặc định 1 giờ.
- **5.4 Load balancing:** Nginx nhận traffic ở cổng 8080 và proxy tới service `agent`; Compose cho phép tăng số instance bằng `docker compose up --scale agent=3`. Redis là nơi dùng chung để lưu session.
- **5.5 Test stateless:** `test_stateless.py` tạo session, gửi 5 lượt chat, in `served_by` và đọc lại history. Script này xác minh session/history; nó không tự kill một instance. Chưa có output test cá nhân được cung cấp nên chưa khẳng định các lượt thực tế đã đi qua nhiều instance.

## Part 6: Final Project — `python check_production_ready.py`

Lần chạy đầy đủ trong **WSL/Linux với virtual environment Python 3.12 và Docker**:

```
📋 Checklist Deliverable
   ✅ Dockerfile (multi-stage, < 500 MB)
   ✅ docker-compose.yml (agent + redis)
   ✅ .dockerignore
   ✅ Health check endpoint (GET /health)
   ✅ Readiness endpoint (GET /ready)
   ✅ API Key authentication
   ✅ Rate limiting
   ✅ Cost guard
   ✅ Config từ environment variables
   ✅ Structured logging
   ✅ Graceful shutdown
   ✅ Public URL ready (Railway / Render config)
Result: 12/12 tiêu chí đạt · 43/43 checks passed
🎉 PASS 12/12 — PRODUCTION READY!
```

Kết quả chi tiết: Docker build thành công trong 12 giây, image 238 MB; rate limit trả 429 sau 5 request thành công; cost guard trả 402 ở request đầu tiên với budget test rất thấp; 12 dòng log hợp lệ JSON. Khi gửi SIGTERM trong lúc có request, request vẫn trả 200 và process thoát exit code 0. `docker stop` thoát exit code 0 trong 1.0 giây. Khi Redis mất kết nối, `/ready` trả 503.

## Part 7: Benchmark & Observability

Chi tiết số liệu trong [BENCHMARK_REPORT.md](BENCHMARK_REPORT.md); bằng chứng trong `06-lab-complete/benchmark-observability/develop/reports/`.

- **Exercise 7.1:** thêm metric `agent_question_length_chars` (Histogram, bucket 20/50/100/200/500/1000/2000 ký tự) vào `develop/app.py`. Dùng Histogram chứ không dùng label `length=...` vì độ dài câu hỏi có vô số giá trị → mỗi giá trị là một time series → cardinality bùng nổ. Mẫu `/metrics`: `reports/metrics_v2_sample.txt`.
- **Exercise 7.2:** load test 4 mức concurrency và 3 mức `MOCK_SLOW_RATE` — bảng 2.1, 2.2 trong BENCHMARK_REPORT.
- **Exercise 7.3:** v1 4.3% → v2 91.3% → v2 sau khi sửa KB 100% (23/23, 0 regression). Job CI: [.github/workflows/eval.yml](.github/workflows/eval.yml). **Cách exit code chặn merge:** `run_eval.py` trả exit code 1 khi accuracy < `--min-accuracy` hoặc có câu regression so với `--baseline`; GitHub Actions coi bước có exit code ≠ 0 là fail → job `quality-gate` fail → khi bật branch protection "Require status checks to pass", nút Merge bị khoá. Đã kiểm chứng: chạy v1 với baseline v2 → 20 regression, exit code 1 (`reports/eval_v1_vs_v2.json`).

## AI log

| # | Hỏi AI (Claude Code) gì | Nhận được gì | Tự sửa / tự kiểm tra thế nào |
|---|---|---|---|
| 1 | Hướng dẫn và giải thích các bước CP1–CP5 khi gặp lỗi (`/health` Not Found, lỗi proxy `curl -x`, lỗi pipe Docker, ý nghĩa `AGENT_API_KEY`) | Giải thích nguyên nhân và lệnh sửa | Chạy lại lệnh và xem kết quả trên máy |
| 2 | Hoàn thiện code Part 6 trong `06-lab-complete/app/` (config, auth, rate limiter, cost guard, redis client, main) | Code: config từ env, API key so sánh bằng `hmac.compare_digest`, rate limit sliding window bằng Redis sorted set, cost guard `INCRBYFLOAT` theo ngày (402), `/health` + `/ready` (503 khi Redis chết hoặc đang shutdown), JSON logging, graceful shutdown qua SIGTERM | AI phát hiện và sửa lỗi thụt lề `/health` nằm trong class `AskRequest` ở bản cũ. Chạy checker trong WSL/Linux bằng Python 3.12: PASS 12/12, 43/43 checks; request in-flight trả 200 khi nhận SIGTERM, process thoát exit code 0 |
| 3 | Viết `Dockerfile` multi-stage, `.dockerignore`, `docker-compose.yml`, `railway.toml`, `render.yaml` | File cấu hình; non-root user, HEALTHCHECK bằng Python (image slim không có curl), `exec uvicorn` để nhận SIGTERM | Checker build image thành công trong 12 giây, image 238 MB; Docker `stop` exit 0 trong 1.0 s |
| 4 | Cài môi trường WSL (mặc định Python 3.14, pip hệ thống bị PEP 668 chặn cài package) | Cài `uv`, tạo virtual environment Python 3.12 | Cài dependencies trong venv và chạy checker trên WSL/Linux → PASS 12/12 |
| 5 | Làm CP7: thêm metric 7.1, chạy load test + eval, sửa KB, viết job CI | Metric Histogram độ dài câu hỏi; script chạy benchmark; 2 tài liệu KB mới (HPA, JWT) theo lời giải CODE_LAB; `.github/workflows/eval.yml` | Mọi số trong BENCHMARK_REPORT lấy từ file JSON đã chạy thật (log trong `reports/cp7_run_log*.txt`); eval sau khi sửa đạt 23/23; chạy mô phỏng job CI trong WSL → gate PASS, exit 0 |
| 6 | Viết `BENCHMARK_REPORT.md` mục 1–3, phần Part 3 / Part 6 / Part 7 của file này | Bản nháp nhận xét và bảng số liệu | Đối chiếu từng con số với file JSON tương ứng |
