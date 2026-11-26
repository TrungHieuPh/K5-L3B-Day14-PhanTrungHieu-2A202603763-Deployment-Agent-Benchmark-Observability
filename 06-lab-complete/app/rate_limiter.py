"""
Rate limiting (tiêu chí 7) — sliding window log trên Redis sorted set.

  • Mỗi API key tối đa RATE_LIMIT_PER_MINUTE request trong 60 giây
  • Vượt giới hạn → HTTP 429 + header Retry-After
  • State nằm trong Redis → mọi worker / instance dùng chung, còn nguyên sau khi restart agent
"""
import hashlib
import math
import time
import uuid

from fastapi import HTTPException

from app.config import settings
from app.redis_client import r

WINDOW_SECONDS = 60


def _redis_key(api_key: str) -> str:
    # Lưu hash thay vì key gốc → ai đọc được Redis cũng không lấy được API key
    return "ratelimit:" + hashlib.sha256(api_key.encode()).hexdigest()[:16]


def check_rate_limit(key: str) -> None:
    redis_key = _redis_key(key)
    now = time.time()
    member = f"{now}:{uuid.uuid4().hex}"   # member phải duy nhất, kể cả 2 request cùng thời điểm

    # MULTI/EXEC: 4 lệnh chạy liền một khối → 2 worker không chen ngang nhau (tránh race
    # "đọc count rồi mới ghi" khiến cả hai cùng lọt qua giới hạn).
    pipe = r.pipeline(transaction=True)
    pipe.zremrangebyscore(redis_key, 0, now - WINDOW_SECONDS)   # bỏ request cũ hơn 60s
    pipe.zadd(redis_key, {member: now})                         # ghi request hiện tại
    pipe.zcard(redis_key)                                       # đếm trong cửa sổ
    pipe.expire(redis_key, WINDOW_SECONDS + 1)                  # key tự xoá khi hết dùng
    _, _, count, _ = pipe.execute()

    if count > settings.rate_limit_per_minute:
        r.zrem(redis_key, member)          # request bị chặn không tính vào quota
        oldest = r.zrange(redis_key, 0, 0, withscores=True)
        retry_after = WINDOW_SECONDS
        if oldest:
            retry_after = max(1, math.ceil(oldest[0][1] + WINDOW_SECONDS - now))
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded: {settings.rate_limit_per_minute} requests / {WINDOW_SECONDS}s",
            headers={"Retry-After": str(retry_after)},
        )
