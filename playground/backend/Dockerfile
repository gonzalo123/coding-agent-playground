# Build from the repo root: docker build -f playground/backend/Dockerfile .

# --- Stage 1: virtualenv ---------------------------------------------------
FROM python:3.13-slim AS venv
COPY --from=ghcr.io/astral-sh/uv:0.9.29 /uv /usr/local/bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/backend/.venv UV_PYTHON_DOWNLOADS=never
COPY . /src
WORKDIR /src
RUN uv sync --frozen --package playground-backend --no-dev

# --- Stage 2: runtime image ------------------------------------------------
# Runs as root on purpose: it needs the Docker socket, which is root-equivalent on the host
# anyway (see playground/README.md).
FROM python:3.13-slim
COPY --from=venv /opt/backend/.venv /opt/backend/.venv
COPY playground/backend/app /srv/app
ENV PATH=/opt/backend/.venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv
EXPOSE 8000
# Binds to the ingress network IP only (see app/serve.py), never to the cap-* networks.
CMD ["python", "-m", "app.serve"]
