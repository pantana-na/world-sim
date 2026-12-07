# Stage 1: Build Phaser 3 + React/Vite/TypeScript SPA (SHA-256 pinned base image)
FROM node:22-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb AS frontend-builder
WORKDIR /app/frontend
ENV NODE_OPTIONS=--max-old-space-size=2048
COPY frontend/package.json frontend/package-lock.json ./
RUN npm install --no-audit --no-fund --no-save --fetch-retries=5 --maxsockets=4
COPY frontend/ ./
RUN npm run build

# Stage 2: Non-root Python 3.12 Cloud Run Runtime (SHA-256 pinned base image)
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS runtime
WORKDIR /app

RUN groupadd --gid 10001 appgroup && \
    useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin appuser

COPY pyproject.toml ./
COPY backend/ ./backend/
COPY agents/ ./agents/
RUN pip install --no-cache-dir ".[gcp]"

COPY --from=frontend-builder /app/frontend/dist ./frontend/dist

RUN chown -R appuser:appgroup /app
USER 10001

ENV ENV=prod \
    PORT=8080 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend:/app \
    FRONTEND_DIST_DIR=/app/frontend/dist

EXPOSE 8080
CMD ["uvicorn", "world_sim.app:app", "--host", "0.0.0.0", "--port", "8080"]
