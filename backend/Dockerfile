# PaperPilot API (FastAPI + LangGraph). Build context: ./backend
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Install dependencies first (cached layer), then the app.
COPY pyproject.toml ./
RUN mkdir paperpilot && touch paperpilot/__init__.py \
 && pip install ".[anthropic,openai,google,groq]" \
 && rm -rf paperpilot

COPY paperpilot ./paperpilot
RUN pip install --no-deps .

# Papers + conversation memory live here. On Render, mount a persistent disk at /data
# (paid plans); on the free plan this is ephemeral and resets on each deploy/restart.
ENV PAPERPILOT_DATA_DIR=/data \
    PORT=8000
RUN mkdir -p /data && useradd --create-home --uid 10001 app && chown -R app /data
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD python -c "import urllib.request,os;urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/api/health')"

# Render injects $PORT. One worker: the SQLite checkpointer and paper cache are per-process.
CMD ["sh", "-c", "uvicorn paperpilot.server:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
