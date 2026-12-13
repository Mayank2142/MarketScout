FROM node:22-bookworm-slim AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# The TypeScript suite imports this published brief during its type check.
COPY samples/clear/brief.json /samples/clear/brief.json
RUN npm run fonts && npm run build

FROM ghcr.io/astral-sh/uv:0.13.14 AS uv
FROM python:3.11-slim-bookworm AS app
WORKDIR /app
COPY --from=uv /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project \
    && groupadd --gid 10001 scout \
    && useradd --uid 10001 --gid scout --no-create-home scout \
    && install -d -o scout -g scout /var/lib/scout
COPY src/ ./src/
COPY --from=frontend /build/dist ./frontend/dist

ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONPATH=/app/src \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHON_DOTENV_DISABLED=1
USER scout
