# The agent's API (homework 4). `docker compose up` builds this and starts it with Redis.
FROM python:3.12-slim

ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never PYTHONUNBUFFERED=1 \
    TIKTOKEN_CACHE_DIR=/app/.cache/tiktoken
COPY --from=ghcr.io/astral-sh/uv:0.12.18 /uv /usr/local/bin/uv
WORKDIR /app

# Dependencies first, so a code change doesn't reinstall them.
COPY pyproject.toml uv.lock .python-version README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src
COPY main.py agent.yaml rag.yaml service.yaml config.yaml ./
COPY prompts ./prompts
# The index (chunks, contexts, embeddings) and the job-postings database's sources. The raw
# documents (data/rag/raw) are not needed to serve.
COPY data/rag/chunks.jsonl data/rag/chunks_fixed.jsonl data/rag/documents.jsonl \
     data/rag/embeddings.jsonl data/rag/manifest.json ./data/rag/
COPY data/archive/scraped ./data/archive/scraped
COPY data/scraped ./data/scraped
RUN uv sync --frozen --no-dev

# The cross-encoder (0.57 GB) and the tokenizer's tables go into the image, so the service
# starts without downloading anything.
RUN uv run --no-sync python -c \
    "from rag.search import CrossEncoder; CrossEncoder('BAAI/bge-reranker-v2-m3-int8')('a', ['a'])" \
 && uv run --no-sync python -c "import tiktoken; tiktoken.get_encoding('o200k_base')"

RUN useradd --create-home --uid 1000 app && mkdir -p data/agent && chown -R app data/agent .cache
USER app
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=5s --start-period=60s --retries=6 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"
CMD ["uv", "run", "--no-sync", "uvicorn", "service.app:app", "--host", "0.0.0.0", "--port", "8000"]
