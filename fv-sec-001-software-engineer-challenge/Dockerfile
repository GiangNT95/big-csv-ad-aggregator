FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.17 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1

# Dependencies first (cached layer), pinned by uv.lock.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY aggregator.py ./
COPY ad_aggregator ./ad_aggregator

ENTRYPOINT ["/app/.venv/bin/python", "aggregator.py"]
CMD ["--help"]
