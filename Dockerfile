FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    APP_MODE=demo \
    PROMPTSTUDIO_ENABLE_FAKE_PROVIDER=false \
    PROMPTSTUDIO_HOST=0.0.0.0 \
    PROMPTSTUDIO_DB_PATH=/app/data/promptstudio.db \
    PROMPTSTUDIO_DEMO_DATA_DIR=/app/demo_data \
    PORT=8110

RUN groupadd --system appuser && useradd --system --gid appuser --create-home appuser

WORKDIR /app

COPY promptstudio /app/promptstudio
COPY demo_data /app/demo_data

RUN pip install --no-cache-dir /app/promptstudio \
    && mkdir -p /app/data \
    && chown -R appuser:appuser /app/data /app/demo_data

USER appuser

EXPOSE 8110

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", 8110)}/health', timeout=3)" || exit 1

CMD ["sh", "-c", "exec uvicorn promptstudio.api.main:app --host 0.0.0.0 --port ${PORT:-8110}"]
