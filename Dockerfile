# WorkforceOS: one image with the API and the built React app (FastAPI serves both, on one origin).
#   docker build -t workforceos .
#   docker run -p 8000:8000 --env-file backend/.env.production workforceos
# Settings are environment variables only (docs/DEPLOY.md); nothing secret is baked into the image.
# Base images: the official Docker Hub images, pulled from the AWS public mirror (no Docker Hub rate limits).

# ---- 1. build the frontend
FROM public.ecr.aws/docker/library/node:22-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- 2. the API, plus the built frontend
FROM public.ecr.aws/docker/library/python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    APP_ENV=production FRONTEND_DIST=/app/frontend-dist
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install -r requirements.txt
COPY backend/ ./
COPY --from=frontend /frontend/dist /app/frontend-dist
RUN useradd --system --no-create-home --uid 10001 workforceos
USER workforceos
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/api/live', timeout=4)"
CMD ["./scripts/start.sh"]
