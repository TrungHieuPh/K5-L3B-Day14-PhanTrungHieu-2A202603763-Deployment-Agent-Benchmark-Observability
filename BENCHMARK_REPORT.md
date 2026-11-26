# Benchmark & Observability Report — Day 14

> Mọi con số dưới đây lấy từ report JSON trong `06-lab-complete/benchmark-observability/develop/reports/`
> (log đầy đủ của lần chạy: `reports/cp7_run_log.txt` và `reports/cp7_run_log_part2.txt`).

**Họ tên:** Phan Trung Hieu — MSSV 2A202603763
**Ngày chạy:** 2026-11-26
**Môi trường:** Laptop AMD Ryzen 5 4600H, Windows 11 Pro + WSL2 Ubuntu (kernel 6.6.87.2, 12 vCPU, 7.5 GiB RAM cấp cho WSL), Python 3.11.18. Agent và `load_test.py` chạy chung một máy (localhost), agent = 1 process uvicorn.

---

## 1. SLO của agent

| SLI | SLO | Lý do chọn ngưỡng này |
|---|---|---|
| p95 latency `/ask` | < 500 ms | Một LLM call mock bình thường mất ~150–250 ms; 500 ms chừa ~2× cho retrieval và hàng đợi mà người dùng vẫn thấy "nhanh". Đây cũng là ngưỡng `load_test.py` dùng để báo PASS/FAIL nên bảng 2.1 so sánh trực tiếp được. Dùng p95 chứ không dùng average vì average che mất 5% request chậm nhất (xem 2.2). |
| Error rate `/ask` | < 2 % | Upstream LLM mock có tỉ lệ lỗi cấu hình 1% (`MOCK_ERROR_RATE=0.01`); đặt SLO 2% để có error budget gấp đôi mức lỗi nền, vượt mức đó nghĩa là có sự cố thật chứ không phải nhiễu. |
| Accuracy trên golden dataset | ≥ 80 % (gate mặc định), mục tiêu 100 % sau khi sửa KB | 80% là ngưỡng mặc định của `run_eval.py`; kèm điều kiện **không regression** so với baseline. Sau khi sửa KB đạt 23/23 nên nâng gate lên `--min-accuracy 1.0` để khoá kết quả này. |

---

## 2. Benchmark hiệu năng (develop, `load_test.py`)

### 2.1 Concurrency vs latency (agent v2)

Lệnh: `python load_test.py --url http://localhost:8002 --requests 300 --concurrency <c> --out reports/load_v2_c<c>.json` (v2 chạy với `MOCK_SLOW_RATE=0.03` mặc định).

| Concurrency | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error rate | SLO |
|---|---|---|---|---|---|---|
| 1 | 4.25 | 190.1 | 219.5 | 1705.3 | 2.00 % (6× 503) | ✅ PASS |
| 10 | 35.24 | 191.8 | 223.1 | 1696.1 | 3.67 % (11× 503) | ❌ FAIL (error rate) |
| 50 | 119.61 | 197.7 | 299.4 | 1678.0 | 0.33 % (1× 503) | ✅ PASS |
| 100 | 52.3 | 415.9 | 3420.5 | 4240.7 | 1.67 % (5× 503) | ❌ FAIL (p95) |

Nguồn: `reports/load_v2_c1.json`, `load_v2_c10.json`, `load_v2_c50.json`, `load_v2_c100.json`.

**Nhận xét:** RPS gần như tuyến tính ở mức thấp (c=1 → c=10: 4.25 → 35.24, ×8.3) vì mỗi request phần lớn chỉ là *chờ* LLM (`asyncio.sleep`), event loop rảnh để xử lý request khác, nên p50 gần như không đổi (~190 ms). Lên c=50 RPS tăng tiếp (119.61) nhưng p95 đã nhích từ ~220 lên 299 ms: bắt đầu có hàng đợi. Ở c=100 RPS **giảm** còn 52.3 và p50 tăng gấp đôi (415.9 ms), p95 lên 3420.5 ms: agent chỉ có 1 process / 1 event loop, phần CPU của mỗi request (parse JSON, pydantic, ghi log, cập nhật metrics) cộng với việc client load test chạy cùng máy khiến request phải xếp hàng, latency tăng mà throughput không tăng — hệ thống đã qua điểm bão hoà. Muốn tăng tiếp phải scale ngang (nhiều worker/instance, xem CP8) chứ không phải tăng concurrency.

Về error rate: lỗi đều là 503 do mock LLM ném lỗi ngẫu nhiên (cấu hình 1%). Với mẫu 300 request, số lỗi dao động mạnh giữa các lần chạy (1 đến 11 lỗi), nên mức c=10 FAIL vì 3.67% là do nhiễu của mẫu nhỏ chứ không do concurrency (c=50 cao hơn mà chỉ 0.33%). Bài học: error rate cần đo trên cửa sổ dài/nhiều request mới kết luận được.

### 2.2 Tail latency

Lệnh: bật lại v2 với từng giá trị `MOCK_SLOW_RATE`, chạy `--requests 300 --concurrency 20`.

| `MOCK_SLOW_RATE` | avg (ms) | p95 (ms) | p99 (ms) |
|---|---|---|---|
| 0 | 191.3 | 221.2 | 240.8 |
| 0.03 (mặc định) | 241.1 | 224.2 | 1711.7 |
| 0.1 | 342.9 | 1688.9 | 1705.8 |

Nguồn: `reports/load_v2_slow_0.json`, `load_v2_slow_0.03.json`, `load_v2_slow_0.1.json`.

**Nhận xét:** Mỗi request "chậm" bị cộng thêm ~1500 ms. Với 3% request chậm, **p99** nhảy từ 240.8 lên 1711.7 ms (×7) trong khi p95 gần như không đổi (221.2 → 224.2 ms) vì 3% < 5% nên chưa lọt vào p95; khi tăng lên 10% thì p95 cũng vọt lên 1688.9 ms. Như vậy percentile đuôi (p99, rồi p95) là chỉ số nhạy nhất với request chậm. Average chỉ tăng từ 191.3 lên 241.1 ms (+26%) — nhìn average thì tưởng hệ thống vẫn ổn, trong khi thực tế cứ 100 người dùng có 3 người phải chờ gần 2 giây. SLO đặt theo average sẽ che mất trải nghiệm tệ của nhóm người dùng đó, và average còn bị kéo lệch bởi vài giá trị cực lớn, nên SLO phải đặt theo p95/p99.

---

## 3. Benchmark chất lượng (develop, `eval/run_eval.py`)

| Chỉ số | Agent v1 | Agent v2 | Agent v2 (sau khi sửa KB) |
|---|---|---|---|
| Accuracy | 4.3 % (1/23) | 91.3 % (21/23) | 100.0 % (23/23) |
| Avg tokens / câu | 57.0 | 108.7 | 113.7 |
| Tổng cost (USD) | 0.000403 | 0.000756 | 0.000790 |
| Cost / câu đúng (USD) | 0.00040275 | 0.00003599 | 0.00003436 |
| Quality gate | FAIL (gate 80%) | PASS (gate 80%, 0 regression so với v1) | PASS (gate 100%, 0 regression so với v2) |

Nguồn: `reports/eval_v1.json`, `eval_v2.json`, `eval_v2_fixed.json`.

Kiểm tra gate bắt được regression: chạy v1 với `--baseline reports/eval_v2.json` → accuracy 4.3%, **20 câu regression**, gate ❌ FAIL, **exit code 1** (`reports/eval_v1_vs_v2.json`). Đây chính là cơ chế chặn merge trong CI (file `.github/workflows/eval.yml`): bước eval trả exit code ≠ 0 → job fail → PR không merge được khi bật branch protection "require status checks".

**Những câu v2 trả lời sai ban đầu và cách bạn sửa:**

| ID | Keyword bị thiếu | Bạn đã sửa gì |
|---|---|---|
| security-02 ("JWT khác gì API key trong xác thực?") | `token`, `hết hạn`, `chữ ký` | Nguyên nhân: retrieval miss — KB không có tài liệu nào chứa keyword "jwt", agent trả câu chung chung. Thêm vào `KNOWLEDGE_BASE` (`develop/utils/mock_llm.py`) tài liệu keyword `["jwt"]` mô tả JWT là token có chữ ký số, có thời điểm hết hạn, khác API key cố định. |
| scaling-03 ("Kubernetes HPA scale dựa trên những chỉ số nào?") | `cpu`, `memory`, `custom metrics` | Nguyên nhân: retrieval miss — không có tài liệu về HPA. Thêm tài liệu keyword `["hpa", "kubernetes", "autoscal"]` nói HPA scale theo CPU, memory hoặc custom metrics. |

Sau khi sửa, eval lại với `--min-accuracy 1.0 --baseline reports/eval_v2.json`: 2 câu được cải thiện, 0 regression (các câu cũ vẫn lấy đúng tài liệu cũ vì tài liệu mới được thêm vào cuối danh sách và chỉ khớp keyword riêng của nó).

**Nhận xét về trade-off chất lượng / chi phí / latency giữa v1 và v2:**

v2 thêm bước retrieval (RAG) nên prompt dài hơn: avg tokens gần gấp đôi (57.0 → 108.7) và tổng cost tăng 1.9× (0.000403 → 0.000756 USD). Nhưng accuracy tăng từ 4.3% lên 91.3%, nên **cost / câu đúng giảm ~11×** (0.00040275 → 0.00003599 USD): v1 rẻ mỗi câu nhưng gần như toàn trả lời sai, tiền bỏ ra là phí. Vì vậy so sánh hai phiên bản phải dùng cost / câu đúng chứ không phải cost / câu. Sửa KB tăng thêm 5 token/câu (108.7 → 113.7) nhưng cost / câu đúng còn giảm tiếp (0.00003436).

Về latency: p50 v2 cao hơn v1 khoảng 35 ms (197.5 so với 162.6 ms) do bước retrieval (~20 ms) và prompt dài hơn. p95 của lần eval v2 đầu tiên là 1532.7 ms là do 2/23 câu (scaling-02, slo-01) trúng request chậm ngẫu nhiên của `MOCK_SLOW_RATE`; lần eval sau khi sửa không trúng câu chậm nào nên p95 = 219.1 ms — chênh lệch này là ngẫu nhiên, **không** phải do sửa KB. Với 23 mẫu, p95 eval không đủ tin cậy để kết luận về latency; latency phải đánh giá bằng load test ở mục 2.

---

## 4. Observability stack (production)

> Phần này thuộc CP8 (Part 7 Bước 2 — Prometheus/Grafana/Jaeger bằng Docker), chưa thực hiện.

### 4.1 Screenshot

- [ ] Dashboard Grafana khi đang có tải (thấy rõ Golden Signals)
- [ ] Một trace chậm trong Jaeger (thấy span nào chiếm thời gian)
- [ ] Một trace lỗi trong Jaeger (có event `exception`)
- [ ] Trang Alerts của Prometheus với ít nhất 1 alert đang **firing**

### 4.2 Thí nghiệm "phá hệ thống"

| # | Thay đổi | Alert nào firing | Thời gian từ lúc đổi → firing | Panel nào phản ánh rõ nhất |
|---|---|---|---|---|
| A | `MOCK_ERROR_RATE=0.2` | | | |
| B | `MOCK_SLOW_RATE=0.3` | | | |
| C | `LLM_MODEL=mock-llm-large` | | | |
| D | `docker pause` 1 instance | | | |
| E | `AGENT_VERSION=v1` | | | |

**Thí nghiệm E không làm alert nào firing. Bạn sẽ phát hiện loại sự cố này trong production bằng cách nào?**

...

### 4.3 Debug bằng trace

Chọn 1 trace chậm nhất bạn tìm được:

- `trace_id`: ...
- Tổng thời gian: ... ms
- Span chiếm nhiều thời gian nhất: ... (... ms, ...%)
- Dòng log tương ứng (grep theo `trace_id`):

```json

```

---

## 5. Benchmark scaling (production, Locust headless, 100 users, 2 phút)

> Phần này thuộc CP8, chưa thực hiện.

| Số instance | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Failures |
|---|---|---|---|---|---|
| 1 | | | | | |
| 3 | | | | | |

**Giải thích kết quả:** Scale có cải thiện p95 không? Nút thắt nằm ở đâu?

...

---

## 6. Kết luận

- 3 điều học được về benchmark & observability (từ CP7):
  1. Average đánh lừa: 3% request chậm làm p99 tăng ×7 (240.8 → 1711.7 ms) trong khi average chỉ tăng 26% — SLO phải đặt theo p95/p99.
  2. Tăng concurrency chỉ tăng throughput tới điểm bão hoà: 1 process agent đạt 119.61 RPS ở c=50 nhưng ở c=100 RPS giảm còn 52.3 và p95 lên 3420.5 ms. Qua điểm đó phải scale ngang.
  3. So sánh phiên bản phải dùng chất lượng + chi phí cùng lúc (cost / câu đúng), và quality gate dựa trên exit code + baseline giúp bắt regression tự động (v1 so với baseline v2 → 20 regression, exit 1).
- Nếu đưa agent này lên production thật, bạn sẽ thêm metric / alert nào nữa?

  (Điền sau CP8.)
