"""
Production AI Agent — Part 6 Final Project

Chạy:   uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2
Chấm:   python check_production_ready.py
"""
import json
import logging
import signal
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional

import redis
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.auth import verify_api_key
from app.config import settings
from app.cost_guard import check_budget, estimate_tokens, record_cost
from app.rate_limiter import check_rate_limit
from app.redis_client import redis_healthy
from utils.mock_llm import ask as llm_ask


# ─────────────────────────────────────────────────────────
# Structured logging (tiêu chí 10): mỗi dòng log = 1 JSON object
# ─────────────────────────────────────────────────────────
class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "lvl": record.levelname,
            "event": record.getMessage(),
        }
        data.update(getattr(record, "fields", {}))   # field phụ: logger.info(..., extra={"fields": {...}})
        if record.exc_info:
            data["exc"] = self.formatException(record.exc_info)
        # json.dumps tự escape dấu " và xuống dòng → dòng log luôn là JSON hợp lệ
        return json.dumps(data, ensure_ascii=False)


_handler = logging.StreamHandler()
_handler.setFormatter(JsonFormatter())
logging.basicConfig(level=logging.INFO, handlers=[_handler], force=True)
logger = logging.getLogger("agent")


# ─────────────────────────────────────────────────────────
# Graceful shutdown (tiêu chí 11)
#   uvicorn đã tự xử lý SIGTERM: ngừng nhận kết nối mới, chờ request đang chạy xong rồi thoát.
#   Ta chỉ "móc thêm" vào handler đó để /ready trả 503 ngay khi bắt đầu tắt (load balancer
#   ngừng gửi request mới tới), rồi GỌI LẠI handler cũ của uvicorn — không gọi thì process không tắt.
# ─────────────────────────────────────────────────────────
_state = {"shutting_down": False}


def _install_sigterm_hook() -> None:
    previous = signal.getsignal(signal.SIGTERM)

    def on_sigterm(signum, frame):
        _state["shutting_down"] = True       # không log ở đây: logging trong signal handler có thể deadlock
        if callable(previous):
            previous(signum, frame)

    try:
        signal.signal(signal.SIGTERM, on_sigterm)
    except ValueError:                       # không phải main thread → để nguyên handler của uvicorn
        pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    _install_sigterm_hook()
    logger.info("startup", extra={"fields": {
        "environment": settings.environment,
        "rate_limit_per_minute": settings.rate_limit_per_minute,
        "daily_budget_usd": settings.daily_budget_usd,
    }})
    yield
    # Tới đây uvicorn đã chờ xong mọi request đang chạy
    logger.info("shutdown", extra={"fields": {"reason": "graceful"}})


app = FastAPI(title="Production AI Agent", lifespan=lifespan)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    start = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        # Không log header (chứa API key) và không log nội dung câu hỏi
        logger.info("request", extra={"fields": {
            "method": request.method,
            "path": request.url.path,
            "status": status,
            "ms": round((time.perf_counter() - start) * 1000, 1),
        }})


# ─────────────────────────────────────────────────────────
# Xử lý lỗi: trả mã lỗi rõ ràng, KHÔNG lộ stack trace ra client
# ─────────────────────────────────────────────────────────
@app.exception_handler(redis.RedisError)
async def redis_error_handler(request: Request, exc: redis.RedisError):
    logger.error("redis_unavailable", extra={"fields": {"path": request.url.path, "error": type(exc).__name__}})
    return JSONResponse(status_code=503, content={"detail": "Service temporarily unavailable"})


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception):
    logger.error("unhandled_error", exc_info=exc, extra={"fields": {"path": request.url.path}})
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


# ─────────────────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────────────────
class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    user_id: Optional[str] = Field(default=None, max_length=100)


@app.get("/health")
def health():
    """Liveness (tiêu chí 4): process còn sống → 200. KHÔNG kiểm tra Redis."""
    return {"status": "ok"}


@app.get("/ready")
def ready():
    """Readiness (tiêu chí 5): Redis kết nối được và chưa bắt đầu tắt → 200, ngược lại 503."""
    if _state["shutting_down"]:
        return JSONResponse(status_code=503, content={"status": "shutting_down"})
    if not redis_healthy():
        return JSONResponse(status_code=503, content={"status": "not_ready", "redis": "down"})
    return {"status": "ready", "redis": "ok"}


@app.post("/ask")
def ask(body: AskRequest, api_key: str = Depends(verify_api_key)):   # tiêu chí 6: thiếu/sai key → 401
    check_rate_limit(api_key)     # tiêu chí 7: vượt RATE_LIMIT_PER_MINUTE → 429
    check_budget()                # tiêu chí 8: hết DAILY_BUDGET_USD → 402 (kiểm tra TRƯỚC khi gọi LLM)

    answer = llm_ask(body.question)

    input_tokens = estimate_tokens(body.question)
    output_tokens = estimate_tokens(answer)
    cost = record_cost(input_tokens, output_tokens)
    return {
        "question": body.question,
        "answer": answer,
        "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens, "cost_usd": round(cost, 8)},
    }
