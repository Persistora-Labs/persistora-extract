# syntax=docker/dockerfile:1.7
# Persistora Extract: API + background worker + web UI in one image.

# --- web UI (static export) ------------------------------------------------------------------
FROM node:24-bookworm-slim AS web
WORKDIR /web
ENV NEXT_TELEMETRY_DISABLED=1
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY apps/web/ ./
RUN npm run build

# --- Python dependencies ---------------------------------------------------------------------
FROM python:3.15-slim-bookworm AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE NOTICE ./
COPY sdk/python/pyproject.toml sdk/python/README.md sdk/python/
COPY sdk/python/src sdk/python/src
RUN uv sync --frozen --no-dev --no-install-project --extra postgres
COPY src ./src
RUN uv sync --frozen --no-dev --extra postgres --no-editable

# --- runtime ---------------------------------------------------------------------------------
FROM python:3.15-slim-bookworm AS runtime
LABEL org.opencontainers.image.title="Persistora Extract" \
      org.opencontainers.image.description="Open-source, privacy-first document intelligence" \
      org.opencontainers.image.source="https://github.com/Persistora-Labs/persistora-extract" \
      org.opencontainers.image.licenses="Apache-2.0"
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgomp1 \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --system --gid 10001 persistora \
 && useradd --system --uid 10001 --gid persistora --home-dir /app --shell /usr/sbin/nologin persistora \
 && mkdir -p /data \
 && chown persistora:persistora /data
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PERSISTORA_DATA_DIR=/data \
    PERSISTORA_WEB_DIR=/app/web \
    PERSISTORA_CORS_ORIGINS=""
WORKDIR /app
COPY --from=build --chown=root:root /app/.venv /app/.venv
COPY --from=web --chown=root:root /web/out /app/web
USER persistora
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/ready', timeout=4).status == 200 else 1)"
CMD ["persistora-extract", "serve", "--host", "0.0.0.0", "--port", "8000"]
