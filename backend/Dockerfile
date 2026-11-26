# syntax=docker/dockerfile:1.7
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# psycopg uses its binary wheel; these packages keep trafilatura/lxml wheels
# working on slim images and provide a shell for the entrypoint.
# Keep this layer byte-identical to previous builds: it is slow on a throttled
# network and only cached while nothing before it changes.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./
COPY app ./app
COPY migrations ./migrations
COPY alembic.ini ./
COPY docker/entrypoint.sh /usr/local/bin/entrypoint.sh

# Large PyPI index pages (e.g. pydantic-core's 8MB simple index) exceed pip's
# 15s default read timeout on throttled connections, which used to fail the
# build with ResolutionImpossible. A longer timeout plus more retries fixes
# it. PIP_NO_CACHE_DIR=0 re-enables caching so the buildkit cache mount below
# keeps downloaded wheels across rebuilds, without baking them into the layer.
ENV PIP_DEFAULT_TIMEOUT=120 \
    PIP_RETRIES=10 \
    PIP_NO_CACHE_DIR=0

RUN --mount=type=cache,target=/root/.cache/pip \
    pip install . \
    && useradd --create-home --uid 10001 appuser \
    && chmod +x /usr/local/bin/entrypoint.sh \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
    CMD curl -fsS http://127.0.0.1:8000/health/ready || exit 1

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
