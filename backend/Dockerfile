# RoadLens server, for a processor without a GPU. Build from the repository's root:
#   docker build -f backend/Dockerfile .
# Images are named by digest, so the same commit always starts from the same files.

FROM ghcr.io/astral-sh/uv:0.13.9@sha256:d3b601f0c7b118bc1753febf7c41cc80981df678445e0254284eecf84db79a7d AS uv

FROM python:3.12-slim-trixie@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project \
    && rm -rf /opt/venv/lib/python3.12/site-packages/torch/include \
    && rm /opt/venv/lib/python3.12/site-packages/PIL/_imagingmath.*.so
# The last file has the flaw CVE-2026-137940, which has no fix yet, and nothing here uses it.
# docs/security/VULNERABILITIES.md explains this. "rm" fails the build if the file moves.
COPY backend/app app
COPY scripts/fetch_weights.py /app/scripts/fetch_weights.py
# The approved model only. The script checks its SHA-256, and fails the build if it differs.
RUN PYTHONPATH=. /opt/venv/bin/python /app/scripts/fetch_weights.py

FROM python:3.12-slim-trixie@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76
# pip is not needed to run, and is one more thing to keep safe.
RUN python -m pip uninstall -y pip \
    && groupadd --gid 10001 roadlens \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin roadlens \
    && install -d -o roadlens -g roadlens -m 700 /uploads
COPY --from=build /opt/venv /opt/venv
COPY --from=build /app/backend/models /app/backend/models
COPY LICENSE /app/LICENSE
COPY backend/alembic.ini /app/backend/
COPY backend/migrations /app/backend/migrations
COPY backend/app /app/backend/app

ARG ROADLENS_COMMIT=""
ARG ROADLENS_SOURCE_URL="https://github.com/vranasinghe/Road-Lense-AI"
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    YOLO_CONFIG_DIR=/tmp YOLO_VERBOSE=false MPLCONFIGDIR=/tmp \
    MALLOC_ARENA_MAX=2 \
    ROADLENS_HOST=0.0.0.0 ROADLENS_PORT=8000 ROADLENS_DEVICE=cpu ROADLENS_UPLOAD_DIR=/uploads \
    ROADLENS_ENVIRONMENT=production \
    ROADLENS_COMMIT=$ROADLENS_COMMIT ROADLENS_SOURCE_URL=$ROADLENS_SOURCE_URL
LABEL org.opencontainers.image.title="RoadLens AI server" \
      org.opencontainers.image.licenses="AGPL-3.0-only" \
      org.opencontainers.image.source=$ROADLENS_SOURCE_URL \
      org.opencontainers.image.revision=$ROADLENS_COMMIT
WORKDIR /app/backend
USER 10001:10001
EXPOSE 8000
# Ready means that the model is loaded. The first start takes a few seconds.
HEALTHCHECK --interval=15s --timeout=5s --start-period=90s --start-interval=2s --retries=4 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health/ready', timeout=4)"]
CMD ["python", "-m", "app"]
