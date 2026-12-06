# ==============================================================================
# Stage 1: Frontend Builder (React/Vite)
# ==============================================================================
FROM node:22-alpine AS frontend-builder
WORKDIR /app

# Install dependencies first for better layer caching
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

# Copy source and build
COPY frontend/ ./
RUN npm run build


# ==============================================================================
# Stage 2: Backend Builder (Python)
# ==============================================================================
FROM python:3.14-slim AS backend-builder

# uv is pinned to the same version in CI, here and in Cloud Build.
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /bin/uv

# Build the virtual environment at the same path it has in the runtime image:
# a venv stores absolute paths, so it only works where it was created.
WORKDIR /app/backend

# Compile bytecode at build time (faster startup), copy files out of the uv cache
# instead of hard-linking them, use the image's Python, and install wheels only:
# every dependency ships prebuilt wheels, so no compiler is needed.
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_NO_BUILD=1

# Install dependencies from the lockfile only. Copying these two files before the
# source code keeps this layer cached until the dependencies change.
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev


# ==============================================================================
# Stage 3: Final Runtime Image (Unified Container for Cloud Run)
# ==============================================================================
FROM python:3.14-slim

# The image mirrors the repository layout (/app/backend, /app/frontend/dist), so the
# backend finds the React build at the same relative path as in local development.
WORKDIR /app/backend

# Create a non-root user for security (Standard for GCP Cloud Run)
RUN useradd -m -r appuser

# Copy the virtual environment with all dependencies and put it first on PATH.
# Dependencies and code stay owned by root, so the app can read but not modify them.
# Changing their owner afterwards with chown -R would duplicate them in a new layer.
COPY --from=backend-builder /app/backend/.venv ./.venv
ENV PATH="/app/backend/.venv/bin:$PATH"

# Copy backend application source code
COPY backend/app/ ./app/
COPY backend/data/ ./data/
COPY backend/scripts/ ./scripts/

# ChromaDB opens its SQLite database for writing, so the app user owns it
COPY --chown=appuser:appuser backend/chroma_db/ ./chroma_db/

# Copy the compiled React static files
COPY --from=frontend-builder /app/dist /app/frontend/dist

USER appuser

# Set environment variables for production
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PORT=8080

# Expose the port for Cloud Run / Docker Compose
EXPOSE 8080

# Start the FastAPI application via Uvicorn (serves API + React static files).
# The shell only expands $PORT, then `exec` replaces it with Uvicorn, so Uvicorn runs as
# PID 1 and receives SIGTERM from Docker and Cloud Run to shut down gracefully.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
