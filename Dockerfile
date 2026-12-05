FROM node:24-bookworm-slim AS frontend
WORKDIR /web
COPY web/package*.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.13-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.12.13 /uv /usr/local/bin/uv
WORKDIR /app
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/browsers \
    BCRSMAP_DB=/var/data/bcrsmap/planner.sqlite \
    BCRSMAP_REQUIRE_AUTH=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/app/.venv/bin:${PATH}"
COPY pyproject.toml uv.lock ./
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 && \
    uv sync --locked --no-dev --no-install-project && \
    playwright install --with-deps --only-shell chromium && \
    chmod -R a+rX /opt/browsers && \
    useradd --create-home --uid 10001 planner && \
    command -v setpriv && \
    uv cache clean && \
    rm -rf /var/lib/apt/lists/*
COPY backend/bcrsmap/ backend/bcrsmap/
COPY backend/migrations/ backend/migrations/
COPY --from=frontend /web/dist/ web/dist/
EXPOSE 10000
# Create the writable directory after the disk is mounted. Run the server and browser as planner.
CMD ["sh", "-ec", "install -d -m 700 -o planner -g planner /var/data/bcrsmap; export HOME=/home/planner; exec setpriv --reuid=planner --regid=planner --init-groups uvicorn bcrsmap.main:app --app-dir backend --host 0.0.0.0 --port \"${PORT:-10000}\" --no-access-log"]
