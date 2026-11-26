# ============================================================
# Production Dockerfile — multi-stage (tiêu chí 1)
#   Stage 1 (builder): cài dependencies vào /install
#   Stage 2 (runtime): image slim, chỉ copy package đã cài + code, chạy bằng user non-root
# ============================================================

# ---------- Stage 1: builder ----------
FROM python:3.11-slim AS builder

WORKDIR /build
COPY requirements.txt .
# --prefix=/install: gom toàn bộ package vào 1 thư mục để stage sau copy sang
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt


# ---------- Stage 2: runtime ----------
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

# User non-root: container bị chiếm quyền cũng không có quyền root
RUN useradd --create-home --uid 10001 appuser

WORKDIR /app
COPY --from=builder /install /usr/local
COPY --chown=appuser:appuser app/ ./app/
COPY --chown=appuser:appuser utils/ ./utils/

USER appuser
EXPOSE 8000

# Image slim không có curl → dùng Python để gọi /health
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import os, urllib.request as u; u.urlopen('http://127.0.0.1:%s/health' % os.getenv('PORT', '8000'), timeout=2)" || exit 1

# `exec` thay thế shell bằng uvicorn → uvicorn là PID 1, nhận trực tiếp SIGTERM khi `docker stop`.
# ${PORT:-8000}: Railway/Render cấp PORT qua env, local mặc định 8000.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 2"]
