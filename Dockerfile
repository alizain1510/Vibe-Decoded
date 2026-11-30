# One container: FastAPI serves the API and the built frontend on port 8000.
# Build:  docker build -t vibe-decoded .
# Run:    docker run -p 8000:8000 --env-file .env -v vibe-data:/data vibe-decoded

# ---- frontend build ----
FROM node:22-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- runtime ----
# Python 3.13: the pinned packages (networkx 3.7 and others) need 3.12 or newer; tests run on 3.13.
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/data
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend/app backend/app
COPY sample_project sample_project
# tree-sitter grammars are downloaded at build time into a fixed folder, never at request time.
ENV TREE_SITTER_GRAMMAR_DIR=/opt/grammars
RUN cd backend && python -m app.analyzer.languages.setup
COPY --from=frontend /app/frontend/dist frontend/dist
# /data is the data folder; backend/data is the app's fallback if DATA_DIR is set blank by the host.
RUN useradd --create-home --uid 10001 app && mkdir -p /data /app/backend/data && chown app /data /app/backend/data && chown -R app /opt/grammars
USER app
WORKDIR /app/backend
EXPOSE 8000
# Hosts such as Render pass the port to listen on in $PORT; plain Docker uses 8000.
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/api/health' % os.environ.get('PORT', '8000'))"
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
