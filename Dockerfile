# One image for both production (Hugging Face Spaces, Docker SDK) and local
# dev (docker compose). Spaces builds this file from the repo root, routes
# traffic to port 7860, and runs the container as uid 1000.

# Compile the React SPA to static assets; only Node artifacts from this
# stage (frontend/dist) end up in the final image.
FROM node:20-slim AS frontend-build
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r /tmp/requirements.txt

RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user \
    HF_HOME=/home/user/.cache/huggingface \
    PYTHONUNBUFFERED=1
WORKDIR /home/user/app

# Bake the locked MiniLM revision (MODEL_REVISION in matching/embeddings.py)
# into the image. Only embeddings.py is copied first so this layer is rebuilt
# only when that file changes, not on every code edit.
COPY --chown=user matching/__init__.py matching/embeddings.py ./matching/
RUN python -m matching.embeddings

# From here on the model loads from the baked cache only; a missing or
# different revision fails at startup instead of silently downloading.
ENV HF_HUB_OFFLINE=1

COPY --chown=user . .
COPY --from=frontend-build --chown=user /frontend/dist ./frontend/dist

EXPOSE 7860

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7860"]
