# Everything runs through uv, which installs Python 3.12 and the locked dependencies on first use.

.DEFAULT_GOAL := help
.PHONY: help setup models data archive postings label run eval check rag retrieval ask agent agent-eval mcp serve bench demo pitch docker test lint format
REDIS_URL ?= memory://

help: ## List the targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  make %-11s %s\n", $$1, $$2}'

setup: ## Install dependencies and create .env from .env.example
	uv sync
	@test -f .env || (cp .env.example .env && echo "created .env: add your OPENROUTER_API_KEY")

models: ## Pull the Ollama models named in config.yaml
	@for model in $$(uv run python -c "import yaml; print(*[m['model'] for m in yaml.safe_load(open('config.yaml'))['models'].values() if m['provider'] == 'ollama'])"); do \
		ollama pull $$model; \
	done

data: ## Crawl more public job postings from djinni.co into data/
	uv run python main.py crawl-jobs

archive: ## Every Djinni posting's page from the Wayback Machine, cached (about a week)
	uv run python main.py crawl-archive

postings: ## Every collected posting in one format: data/postings/<year>.jsonl
	uv run python main.py build-postings

label: ## Write the golden labels in a page in your browser
	uv run python main.py label

run: ## Run every experiment in config.yaml, then score them (results/)
	uv run python main.py run

eval: ## Re-score stored results without calling any model
	uv run python main.py eval

check: ## Count texts and golden labels, validate the labels
	uv run python main.py check

rag: ## Homework 2: ingest the corpus, measure retrieval, answer and score the test set
	uv run python main.py rag all

retrieval: ## Homework 2 without a key: ingestion and retrieval from the committed caches
	uv run python main.py rag all --offline

ask: ## Ask the corpus: make ask Q="Чи є віддалена робота в Proxet?"
	uv run python main.py rag ask "$(Q)"

agent: ## Homework 3: talk to the agent; its MCP server starts with it
	uv run python main.py agent chat

agent-eval: ## Homework 3: the agent's 35 tasks, 3 runs, against agent.yaml's thresholds
	uv run python main.py agent eval --runs 3 --concurrency 2

mcp: ## Homework 3: the jobs MCP server alone, over HTTP on :8765, for other MCP clients
	uv run python main.py agent mcp --http 8765

serve: ## Homework 4: the API on :8000, Redis in process (or: docker compose up)
	REDIS_URL=$(REDIS_URL) uv run uvicorn service.app:app --port 8000

bench: ## Homework 4: the latency and cost benchmark (TTFT, p50/p99, stages)
	uv run python main.py service bench

demo: ## Homework 4: a narrated live demo of the service, scene by scene (Enter between them)
	uv run python main.py service demo

pitch: ## The course project's pitch: the demo's four scenes for a five-minute talk
	uv run python main.py service demo --pitch

docker: ## Homework 4: the API and Redis in Docker
	docker compose up --build

test: ## Unit tests (offline)
	uv run pytest -q

lint: ## Ruff lint and format check
	uv run ruff check .
	uv run ruff format --check .

format: ## Apply ruff fixes and formatting
	uv run ruff check --fix .
	uv run ruff format .
