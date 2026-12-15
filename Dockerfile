# Stage 1: Build Next.js TypeScript static export
FROM node:22-alpine AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
ARG NEXT_PUBLIC_API_URL=""
ENV NEXT_OUTPUT_EXPORT=1 NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL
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
COPY backend/tests ./tests
COPY backend/seed ./seed
RUN pip install --no-cache-dir .

# Copy built Next.js static export where settings.resolved_frontend_dir expects it
COPY --from=frontend-builder /build/frontend/out /app/frontend/out

RUN mkdir -p /app/backend/data/missions

# Safe limits for a small public server; the host can override them.
ENV PORT=9005 MAX_VIDEO_SECONDS=120 MAX_UPLOAD_MB=50
EXPOSE 9005

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-9005}"]
