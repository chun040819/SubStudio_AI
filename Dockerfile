# syntax=docker/dockerfile:1

# ---- frontend: build the static UI ----
FROM node:22-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- base: Python + ffmpeg 7 (Debian's build includes libass) ----
FROM python:3.12-slim-trixie AS base
COPY --from=ghcr.io/astral-sh/uv:0.9.5 /uv /usr/local/bin/uv
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    FFMPEG_BIN=ffmpeg \
    FFPROBE_BIN=ffprobe \
    DATA_DIR=/data
WORKDIR /app/backend

# ---- test: dev dependencies + tests ----
FROM base AS test
RUN apt-get update \
    && apt-get install -y --no-install-recommends espeak-ng \
    && rm -rf /var/lib/apt/lists/*
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen
COPY backend/ ./
CMD ["pytest", "-q"]

# ---- app: runtime image ----
FROM base AS app
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev
COPY backend/app ./app
COPY backend/fonts ./fonts
COPY --from=frontend /app/frontend/dist /app/frontend/dist
VOLUME /data
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
