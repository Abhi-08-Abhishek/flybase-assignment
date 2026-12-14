# Stage 1: Build Next.js TypeScript static export
FROM node:22-alpine AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Python FastAPI + OpenCV + Static Next.js Workbench
FROM python:3.12-slim
WORKDIR /app/backend

RUN apt-get update && apt-get install -y --no-install-recommends \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY backend/pyproject.toml ./
COPY backend/app ./app
COPY backend/experiments ./experiments
RUN pip install --no-cache-dir .

# Copy built Next.js static export where settings.resolved_frontend_dir expects it
COPY --from=frontend-builder /build/frontend/out /app/frontend/out

# Pre-seed missions DB and benchmark results for zero cold-start latency
RUN python -c "from app.config import settings; from app.index.store import SecurityIndexStore; from app.seed import seed_default_missions; from experiments.run_benchmarks import load_or_run_benchmarks; s = SecurityIndexStore(settings.resolved_db_path); seed_default_missions(s, settings.resolved_missions_dir); load_or_run_benchmarks(s, force=True)"

ENV PORT=9005
EXPOSE 9005

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-9005}"]
