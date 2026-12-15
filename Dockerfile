FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    UV_LINK_MODE=copy \
    DATA_DIR=/app/data \
    STORAGE_DIR=/app/storage

WORKDIR /app

RUN groupadd --system app && useradd --system --gid app appuser

COPY --from=ghcr.io/astral-sh/uv:0.11.0 /uv /uvx /bin/
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
COPY data ./data
COPY scripts ./scripts

RUN uv sync --frozen --no-dev \
    && .venv/bin/python -c "import onprem_ai; print(onprem_ai.__version__)" \
    && mkdir -p /app/storage/outbound /app/storage/models \
    && chown -R appuser:app /app/storage

USER appuser
EXPOSE 8788

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8788/health', timeout=3)"

CMD [".venv/bin/python", "-m", "onprem_ai", "serve", "--host", "0.0.0.0", "--port", "8788"]
