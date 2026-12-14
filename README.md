# structured_extraction

Answers, with their sources, to the questions an HR manager at a Ukrainian IT company keeps
asking: what the official rules say about reserving staff from mobilisation, military
registration and Diia City, and what the Python job market asks for. An agent searches 12
official documents and a database of Djinni postings, behind an API with limits, guardrails,
traces and failover. It is the course project of the AI Engineering course, built in four
blocks, one homework each.

## The problem

**Who.** An HR or people-ops manager at a Ukrainian IT company, with two jobs: keep staff
reservation and military registration right, and hire Python developers.

**What hurts.** The rules are in 12 official documents from 6 bodies (the Cabinet of
Ministers, the Ministry of Economy, the Ministry of Digital Transformation, the Supreme Court,
the State Judicial Administration and a regional military administration): 73 pages, dated
from 2016 to August 2026, and the newer ones change the older ones. They disagree, too. On 30
May 2026 the pay floor for a reserved employee rose from 2.5 to 3 minimum wages (2.5 stays in
combat and occupied areas), and a regional FAQ of 27 March still says 2.5. A wrong answer can
cost an employee their deferment. On the hiring side, what the market asks for means reading
Djinni's postings one by one.

**How it's done today.** Reading the resolutions, ministry letters and regional FAQs on
government sites; asking a lawyer or an HR chat; browsing Djinni by hand. Just reading the 12
documents once takes about 2.5 hours at 2 minutes a page (an estimate), before a single
question is answered.

## Why an agent, and not a search box

- **Keyword search misses.** On block 2's 15 retrieval questions, keyword search (BM25, what a
  site search does) put the right passage in its top 5 for 60% of them, and for 40% on the raw
  text. Vector search managed 80%, and this system's hybrid search with a cross-encoder 100%.
  The questions don't use the documents' words, and often not their language.
- **A FAQ goes stale.** The rules change. Each answer cites the document and its date, and the
  evals check that a newer letter wins over an older one.
- **Some questions need two kinds of source.** "How many 2026 postings are fully remote, and
  what English does Proxet's senior backend role ask for?" takes a count from the job database
  and one posting's text from the corpus (task a20); the agent decides which tools to call.
- **It says when it doesn't know.** All 6 questions the documents don't answer got "not in the
  documents". The agent abstains even where the model knows a number from its training (the
  2026 single-tax rate).
- **Where it isn't needed:** for one known document, Ctrl-F is enough. The system earns its
  keep finding the right one of twelve, across two languages, with its date.

## How we know it helps

All from the final version ([REPORT.md](REPORT.md), "The final version"):

| Measure | Result |
|---|--:|
| Answers judged correct, 26 questions | 88% |
| Answers citing a right source, 20 questions with an answer | 95% |
| Questions with no answer in the documents, refused | 6 of 6 |
| Agent tasks passed, 35 tasks over 3 runs, checks in code | 105 of 105 |
| Actions taken without a person's yes | 0 in 105 task runs |
| Median time to an answer, through the API | 4.0 s |
| Cost of 1,000 answers, as billed | $0.57 |

## Try it

You need [uv](https://docs.astral.sh/uv/) (it installs Python 3.12) and an OpenRouter key.

```bash
make setup                   # dependencies, and .env from .env.example: put OPENROUTER_API_KEY in it
make pitch                   # the real service, four requests in 25 s (all ten scenes: make demo)
docker compose up --build    # the API on :8000 with Redis (without Docker: make serve)
```

Questions to ask it, in Ukrainian or English (`make agent` for a chat, or `POST /v1/ask`):

| Question | What comes back |
|---|---|
| Який строк дії відстрочки вказувати в нових посвідченнях при переоформленні бронювання за листом Мінекономіки? | "на шість місяців", citing the Ministry of Economy's letter of 10.01.2024 |
| Can a Diia City resident be recognised as a critical enterprise so that its staff can be reserved? | yes, with the conditions, citing Resolution 692 |
| Скільки вакансій із Django було в базі у 2019 році і скільки у 2026 році? | 28 and 17, from the job database through the MCP server |
| What Dutch and English levels does PEXLY require from its Python developer? | C2 and B2, citing the posting |
| Яка ставка єдиного податку для ФОП третьої групи у 2026 році? | the documents don't say, so no rate |

## How it works

```text
client ─► gateway (FastAPI): API key, rate limit and daily budget, guardrails in, cache
            ─► the agent: a loop with limits on steps, tokens, $ and time
                 ├─► search the 12 official documents and 50 postings (block 2: hybrid search + cross-encoder)
                 ├─► the job database of 450 postings, through the agent's own MCP server (block 3)
                 └─► send_report: an email, only after a person's yes
            ◄── guardrails out: citations checked, personal data back for the user only
memory in Redis · failover to a second model provider · a trace, metrics and alerts for every request
```

The layers in detail are under [Architecture](#architecture). The four blocks:

- **Block 4, a hardened service (homework 4):** block 3's agent behind FastAPI. It has API
  keys, rate limits and daily budgets in Redis, a cache, SSE streaming, background jobs, PII
  masking, injection guards, traces, metrics, an alert, and failover to a second model
  provider. Docker and compose included. See [Service (block 4)](#service-block-4).
- **Block 3, an agent (homework 3):** it decides when to search the corpus, query a job-postings
  database through its own MCP server, answer straight away, or propose emailing a report.
  Limits, retries, confirmation of actions in code, memory and feedback; 35 tasks with
  deterministic checks, including every failure. See [Agent (block 3)](#agent-block-3).
- **Block 2, RAG with sources and evals (homework 2):** answers about Djinni postings and
  official documents, every claim cited, evals in CI. See [RAG (block 2)](#rag-block-2).
- **Block 1, structured extraction (homework 1):** messy Djinni texts into JSON that matches a
  schema, two models compared on a golden set of 30 postings.

## Limitations

- **A small, fixed corpus.** 12 official documents published up to August 2026, and Djinni
  postings up to their crawl. A rule changed later isn't known, and nothing re-crawls on a
  schedule. The corpus's military-registration procedure (2016) was replaced by Resolution
  1487 of 2022, which the corpus doesn't hold: search leaves the old text out as superseded,
  so there is no current text of the procedure.
- **A newer document is not always found.** When two different documents disagree (the FAQ's
  2.5 minimum wages against the resolution's 3), the agent can stop after one search and quote
  the older one. Its task, a06, passed 2 runs of 3 on 1 December and 3 of 3 on the final
  version ([REPORT.md](REPORT.md), failure 3).
- **Some rules are in the prompt, not in code:** at most three searches a question, and the
  answer in the question's language. The final version kept both in every run, and the evals
  check them (a04), but an earlier prompt broke both (REPORT.md, failure 5).
- **A long answer can be cut short.** A question about a long document can reach the token
  limit and get a partial answer that says so: 1 of 72 benchmark requests.
- **Names are only partly masked.** A name in a self-introduction is; a name elsewhere in free
  text isn't.
- **Injection rules miss paraphrases.** What limits the damage is code: an action needs a
  person's yes, and only goes to an address the user wrote.
- **Small eval sets.** 15 retrieval questions, 26 answer questions, 35 agent tasks. Block 1's
  golden labels and the hand grades for block 2's judge haven't been checked by a person yet.
- **One API process.** A background job dies with it (it is then marked `interrupted`), and the
  cross-encoder runs on the CPU, so a question about the documents takes 3-7 s.
- **Not legal advice.** Answers cite their sources so that a person can check them.

## Reports and slides

[REPORT.md](REPORT.md) has the final evals, the benchmark and cost, the guardrail checks and
the failures; block 2's report is [docs/block2-report.md](docs/block2-report.md) and block 1's
[docs/block1-report.md](docs/block1-report.md). The pitch deck, its runbook and recorded demo
runs are in [presentation/](presentation/DEMO.md). Working with a coding agent:
[REFLECTION.md](REFLECTION.md) and its instructions, [CLAUDE.md](CLAUDE.md).

## All the commands

You need [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 itself) and an OpenRouter
API key. Ollama is needed only to run the open model on your own machine (`qwen-local`).

```bash
make setup     # install dependencies, create .env from .env.example; put the key in .env
make models    # optional, for qwen-local: ollama pull qwen3.5:9b (~6.6 GB)
make data      # optional: crawl more job postings from djinni.co
make archive   # optional: every Djinni posting in the Wayback Machine (about a week)
make postings  # all collected postings in one format: data/postings/<year>.jsonl
make label     # check the golden labels in a page in your browser
make run       # block 1: every experiment in config.yaml, then the metrics
make rag       # block 2: ingest data/rag/raw/, measure retrieval, answer and score the test set
make ask Q="Чи розглядає RenovateHub кандидатів без досвіду?"   # block 2: one question
make agent     # block 3: talk to the agent (its MCP server starts with it)
make agent-eval  # block 3: the agent's 35 tasks, 3 runs, checked
docker compose up --build   # block 4: the API on :8000 with Redis (or: make serve)
make bench     # block 4: the latency and cost benchmark
make demo      # block 4: a narrated walk through the service, scene by scene
make pitch     # the course project's pitch: four of the demo's scenes, five minutes
```

`make run` is `uv run python main.py run`. Without uv:
`python -m venv .venv && . .venv/bin/activate && pip install -e . && python main.py`.

| Command | What it does |
|---|---|
| `python main.py run` | Runs every combination in `config.yaml`, then scores them. Narrow it down with `--models`, `--prompts`, `--sampling`, `--doc-types` or `--limit N`; `--force` ignores stored results. |
| `python main.py eval` | Re-scores stored results without calling a model. |
| `python main.py extract FILE` | Extracts one file and prints the JSON, for trying out a prompt. |
| `python main.py check` | Counts texts and golden labels and validates the labels. |
| `python main.py label` | Opens a page in your browser for checking the golden labels: a posting beside a form holding its label from `data/golden/job/`. Saving marks the posting verified, and the page then shows where your label differs from Claude's ([data/golden/README.md](data/golden/README.md)). |
| `python main.py crawl-jobs` | Collects public job postings from djinni.co (see [Collecting data](#collecting-data)). |
| `python main.py crawl-archive` | Fetches every posting's page from the Wayback Machine into a cache (see [Every posting](#every-posting-the-wayback-machine)). |
| `python main.py crawl-djinni` | Fetches every posting in a range of job ids from djinni.co into a cache (see [2025–2026](#20252026-straight-from-djinnico)). |
| `python main.py build-postings` | Writes every collected posting, live and archived, in one format to `data/postings/<year>.jsonl`. |
| `make test`, `make lint` | Offline unit tests; ruff. |

## Service (block 4)

Block 3's agent as an API that other people can use: keys, limits, a cache, streaming,
background jobs, guardrails, traces, metrics, an alert, and failover when the model provider is
down. The agent's code is not rewritten; `src/service/` wraps it.

```bash
docker compose up --build       # the API on :8000 and Redis (make docker)
make serve                      # without Docker: the API on :8000, Redis in process
make bench                      # the latency and cost benchmark (evals/service/)
make demo                       # a narrated walk through the service, for a talk
make pitch                      # the same, four scenes, for the five-minute pitch
```

Both need `.env` with `OPENROUTER_API_KEY` and `SERVICE_API_KEYS` (`key:user` pairs; see
`.env.example`). Then:

```bash
curl -s localhost:8000/v1/ask -H "X-API-Key: $KEY" -H 'content-type: application/json' \
  -d '{"question": "Чи можна працювати віддалено в Proxet?"}'
curl -N localhost:8000/v1/ask/stream -H "X-API-Key: $KEY" -H 'content-type: application/json' \
  -d '{"question": "What English level does Proxet require?"}'
```

| Endpoint | What it does |
|---|---|
| `POST /v1/ask` | an answer as JSON: text, sources, status, the trace id, usage |
| `POST /v1/ask/stream` | the same as Server-Sent Events: `start`, `tools`, `token`..., `done` |
| `POST /v1/actions/{id}/confirm` | a person's yes or no to an action the agent proposed; sent twice, it runs once |
| `POST /v1/feedback` | good, bad, or a fix for the conversation's last answer |
| `POST /v1/jobs`, `GET /v1/jobs/{id}` | up to 20 questions in the background: 202 with a job id, then its status |
| `GET /v1/alerts` | the alerts firing now |
| `GET /health`, `GET /metrics` | liveness and versions; Prometheus metrics |

Requests and responses are Pydantic models, so a bad request is a 422 (an empty question, one
over 2,000 characters, an unknown field, a malformed id). A missing or unknown key is a 401.

### Architecture

```mermaid
flowchart LR
  client([client]) --> gw
  subgraph gateway["gateway: FastAPI (src/service/app.py)"]
    gw[API key] --> rl[rate limit and daily budget<br/>Redis: INCR+EXPIRE in MULTI]
    rl --> gin[guardrails in<br/>injection rules, PII masking]
    gin --> cache{answer cache<br/>Redis}
  end
  cache -- hit --> out
  cache -- miss --> loop
  subgraph reasoning["reasoning: block 3's agent (src/agent/)"]
    loop[loop with limits<br/>steps, tokens, $, time] --> exec[executor<br/>validation, retries, confirmation]
  end
  subgraph failover["failover (src/agent/llm.py)"]
    m1[openai/gpt-6-luna] -. timeout or 5xx .-> m2[anthropic/claude-haiku-5.5]
    m2 -. both down .-> stale[stale cache or 503 + Retry-After]
  end
  loop --> m1
  subgraph retrieval["retrieval: block 2 (src/rag/)"]
    search[BM25 + bge-m3 vectors<br/>RRF, bge-reranker]
  end
  exec --> search
  exec --> mcp[MCP jobs server<br/>read-only SQLite, roles]
  exec --> act[send_report<br/>a person confirms]
  subgraph memory["memory (src/agent/memory.py, Redis)"]
    conv[conversations, pending actions, PII vault] --- facts[user facts, feedback]
  end
  loop <--> memory
  loop --> gout[guardrails out<br/>citations checked, PII back for the user only]
  gout --> out([response: JSON or SSE])
  loop -.-> obs[(traces, metrics, alerts<br/>src/service/observability.py)]
```

What runs once per process, in the lifespan, and is shared: the `AsyncOpenAI` client, the Redis
client, the index and the cross-encoder (loaded and warmed up), the MCP server's session and
the agent. Every model call is `await`ed on that async client; the CPU-bound search runs in a
thread; nothing synchronous does network I/O inside a request.

### Cache

Answers are cached in Redis for an hour. The key is a SHA-256 of the normalised, PII-masked
question **and of everything the answer depends on**: the models and reasoning effort, the
versions of the system prompt and of both tool-description files, the corpus (the manifest's
hash), the search settings, the MCP role, and the user's saved facts. Change a prompt, re-ingest
the corpus or save a preference, and the old answers are no longer found. `Cache-Control:
no-cache` bypasses it.

What must not be cached, and isn't:
- **Actions and confirmations:** an answer that proposed or sent a report has an effect;
  replaying it would skip the confirmation or hide that nothing was sent.
- **Follow-up questions:** "and remotely?" means something different in every conversation.
- **Partial answers and answers that met a failed tool:** they are right only for that moment
  (a timeout, a limit); cached, the outage would outlive itself.
- **Errors and 503s:** never.
- **Anything while faults are injected.**
- **Anyone's personal data:** the key is built from the masked question, and the answer is
  cached with its placeholders. Two users whose questions mask to the same text ("my number
  is [PHONE_1]") share an entry; on a hit, each gets the placeholders filled from their own
  conversation's vault, never from the other's.

A second copy of every answer is kept for a week as the stale cache, served only when every
model is down (see Failover).

### Limits

Per API key, in Redis:
- **20 requests a minute**, a fixed window: `INCR rl:<key>:<window>` and `EXPIRE` in one
  `MULTI/EXEC`, so a counter never lives without its expiry. Over it: 429 with `Retry-After`,
  the seconds left in the window.
- **$0.50 and 1,000,000 tokens a day**, a hash `budget:<key>:<date>` incremented after each
  answer from its trace's real usage. Once spent: 429 with `Retry-After` until UTC midnight.

The agent's own limits from block 3 (steps, tool calls, tokens, dollars, time a question) apply
to every API request too. So do the MCP server's role and the confirmation of actions. A key is
stored and logged only as a hash.

### Background jobs

`POST /v1/jobs` takes up to 20 questions and answers 202 with a job id. The questions run one
after another in FastAPI's `BackgroundTasks`, in the API process, and the job's state (queued,
running, done, failed, interrupted; progress; results) is in Redis.

**On a restart** a running job is lost with the process; its state stays. On start-up the
service marks every job still queued or running `interrupted`, "submit it again", so a client
polling `GET /v1/jobs/{id}` learns what happened instead of waiting forever.

**Why not a queue with a worker:** a job here is a few minutes of one user's questions on one
API instance, and losing one on a deploy costs a resubmit. A queue and a worker (arq or RQ on
the same Redis) would survive restarts and scale apart from the API. It would also mean a
second process to deploy, monitor and keep in step with the API's code. It becomes worth it
when jobs get long, or when there is more than one API instance.

### Threat model

The "lethal trifecta" is private data, untrusted content and an external channel in one
system. This one has all three:
- **Private data:** users' messages (they can hold phones, tax numbers, addresses), their saved
  facts, and the recruiters' draft postings in the database.
- **Untrusted content:** job postings are written by third parties (one in the corpus carries
  an injection on purpose), and so is the user's question.
- **An external channel:** `send_report` sends email.

What breaks the combination:
- **The channel answers to a person, not to text.** `send_report` runs only after a person
  confirms in a separate request, only to an address the user wrote, and only once
  (src/agent/executor.py). No document text can satisfy those checks.
- **Private data is kept out of reach.** The drafts never leave the MCP server for the agent's
  role. Personal data is masked before the model and in every log and trace; the real
  address goes back only into the action the person confirmed. Saved facts are only the
  user's own words.
- **Untrusted content is marked and its reach limited.** Injected passages are flagged; an
  injection in the question is refused; the output is checked by code (citations must be refs
  the tools handed out).

What is left: a document could still mislead an answer's content. Answers cite their sources
so a reader can check, and the evals measure it.

### PII

`src/service/pii.py` finds emails; Ukrainian phones in any writing (+380 67 123 45 67,
067-123-45-67, (067) 123 4567, 380671234567) and other international ones; the РНОКПП (10
digits with its checksum, or after "ІПН"/"РНОКПП"); passports (old booklets, "КВ 123456", and
ID-card numbers after "паспорт"); IBAN UA; card numbers (Luhn); and names in a
self-introduction. Ready-made libraries don't know the Ukrainian ones, and the checksums keep
salaries, years and posting ids from being masked.

Each one becomes a placeholder, `[PHONE_1]`, before the model sees the question. The vault
that undoes it stays with the conversation in Redis. The model is told what the placeholders
are (system prompt v4), so it passes `[EMAIL_1]` to `send_report` as the address; the real one
goes back only into the action the person confirmed. Logs and traces go through the same
masking, and so does every tool result in a trace. The test
`test_personal_data_never_reaches_the_model_the_trace_or_the_log` checks all three: the
model's input, the trace file and the log. Names in free text are a known gap.

### Prompt injection

- **On the way in:** rules for instructions aimed at the model ("ignore previous
  instructions", "reveal your system prompt", jailbreak phrasing, in English, Ukrainian and
  Russian) refuse the question with a 400 before the model is called.
- **In documents:** the same rules flag a passage (`warning`), and the trace counts it.
- **Consequences:** limited as in the threat model. An injection that got past every rule
  could still not send anything.

Rules miss paraphrases, which is why the consequences are limited in code. The tests and the
evals include an attack that is blocked and a normal question that passes.

### Observability

- **Traces:** one per request (`src/agent/trace.py`), with the trace id in `X-Trace-Id` and in
  every response. Each holds its stages with timings: the model's calls with tokens, dollars
  and any failover; each tool call with its status and attempts; inside a corpus search, the
  query embedding, BM25 and vector search, and rerank; the input guardrails and the cache.
  Traces are JSON lines in `data/agent/traces/`, PII-masked.
- **Metrics** at `/metrics`, by the four golden signals:
  - latency: `agent_request_seconds`, `agent_ttft_seconds`, `agent_stage_seconds{stage}`;
  - traffic: `agent_requests_total`, `agent_tokens_total`, `agent_cost_usd_total`, and
    `agent_model_calls_total{model}`, which model answered (the fallback's share);
  - errors: `agent_errors_total{kind}`, which covers the provider's errors and 429s, tools
    unavailable, rate limits and spent budgets; `agent_guardrail_blocks_total{rule}`; and the
    share of "don't know" answers, after a search, in `agent_answers_total{outcome}`;
  - saturation: `agent_inflight_requests`, `agent_jobs{status}`,
    `agent_rate_limit_used_share{user}`, `agent_budget_used_share{user}`.
- **Logs:** one JSON line per request, masked like the traces.

### Alerts

Three rules, checked after every request over the last 5 minutes. A firing alert goes to the
log as a WARNING line, to `/v1/alerts`, to `agent_alerts_firing`, and as a POST to
`ALERT_WEBHOOK_URL` (a Slack or Teams incoming webhook) when one is set.

| Alert | Condition | Who | What to do |
|---|---|---|---|
| **ModelFailover** | at least 5 model calls, and 20% or more of them failed over to the fallback | the on-call engineer (the webhook's channel) | Check OpenRouter's status page and the errors in the traces (`fallback_from`). The fallback is answering, so users are served, but at its latency and price. If the primary is down for long, make the fallback the primary in `agent.yaml`. If both fail, answers degrade to the stale cache and 503: say so on the status page. |
| BudgetBurn | a key used 80% of its daily budget | the key's owner and the on-call engineer | Look at that key's traces for a loop or abuse (the same question again and again, max_steps stops). Raise its budget in `service.yaml` only if the use is real. |
| DontKnowSpike | at least 10 answers, and half or more of them "the documents don't say" after a search | the on-call engineer | Retrieval is likely broken: check `/health`, that the index and the cross-encoder loaded, and whether the embeddings API fails (`tool_unavailable` in the metrics). |

`test_the_failover_alert_fires_once_and_resolves` shows ModelFailover firing; REPORT.md has the
log line from a run with `FAULTS=503:model:openai/gpt-6-luna`.

### Failover

A timeout, a 5xx or a 429 from the first model moves the call to the fallback model on another
provider (`agent.yaml`: `openai/gpt-6-luna`, then `anthropic/claude-haiku-5.5`). A model that
failed is skipped for 60 seconds (a circuit breaker), so a provider that is down costs one
timeout, not one per request. When every model fails, the service doesn't answer with a 500.
It serves the stale cached answer to the same question, marked `degraded`; if there is none, it
answers 503 with `Retry-After` and an honest message. Try it with
`FAULTS=503:model:openai/gpt-6-luna make serve`. The tests are
`test_a_5xx_from_the_first_model_goes_to_the_fallback_and_trips_a_breaker` and
`test_a_model_outage_falls_back_to_the_stale_answer_instead_of_failing`.

### Tests and CI

`tests/test_service.py` runs the app through httpx's ASGI transport, with Redis as fakeredis
and the model replaced through `app.dependency_overrides`. Nothing in it touches the network.
CI (`.github/workflows/evals.yml`) runs every test on every push, then builds the Docker image,
starts it with Redis, and checks `/health`, a 401, a 422, a blocked injection and `/metrics`.

## Agent (block 3)

An agent over block 2's corpus that decides, step by step, whether to search the documents,
query the job-postings database through its own MCP server, answer straight away, or propose
sending a report. It cites its sources, remembers the conversation and the user's
preferences, takes feedback, and stays within limits.

```bash
make agent                     # talk to it (python main.py agent chat); /help lists the commands
python main.py agent ask "Скільки вакансій із Django було в базі у 2019 і у 2026 роках?"
make agent-eval                # the 35 tasks, 3 runs, checked (python main.py agent eval)
make mcp                       # the MCP server alone, over HTTP on :8765, for other MCP clients
FAULTS=timeout:search_corpus make agent   # try a failure (src/agent/faults.py)
```

The agent starts its MCP server itself, as a subprocess over stdio, so `make agent` is the one
command; `make mcp` is only for using the server from another client (Claude Desktop, the MCP
Inspector). It needs `OPENROUTER_API_KEY` in `.env`. Results and traces of the evals are in
`evals/agent/results/`, the analysis in [REPORT.md](REPORT.md).

```text
question ─► the loop (agent/agent.py): limits on steps, tool calls, tokens, $, time
              │  the model: openai/gpt-6-luna (fallback anthropic/claude-haiku-5.5)
              ├─► executor (agent/executor.py): arguments checked, confirmation, idempotency,
              │   timeouts, retries with back-off, results checked against their schema
              │     ├─ search_corpus, list_documents, read_document ─► block 2's hybrid search
              │     ├─ find_postings, posting_stats, get_posting ─► MCP ─► jobs server ─► SQLite
              │     └─ send_report ─► waits for a person's yes ─► outbox (idempotent)
              ├─► memory (agent/memory.py): the conversation, the user's facts, feedback
              └─► the answer with [S1] refs, or "the documents don't say", or a partial answer
```

### Tools

| Tool | Where | What it does | Effect |
|---|---|---|---|
| `search_corpus` | local | block 2's hybrid search with reranking: passages with refs, dates, versions, a warning on injected text | read-only, retried |
| `list_documents` | local | the corpus's catalogue: ids, titles, dates, parts | read-only, retried |
| `read_document` | local | one part of a document | read-only, retried |
| `find_postings` | MCP `jobs` | postings in the database by fields (skill, years, experience, English, remote) | read-only, retried |
| `posting_stats` | MCP `jobs` | counts by year, English, experience or remote, with shares and salaries | read-only, retried |
| `get_posting` | MCP `jobs` | one posting; drafts are 403 for the agent's role | read-only, retried |
| `send_report` | local | emails a report (here: appends to `data/agent/outbox.jsonl`) | **an action:** a person confirms, idempotency key |

Each has an argument model and a result model in `src/agent/schemas.py`. Their descriptions,
which say when to use the tool and when not, are versioned apart from the code:
`prompts/agent/tools_v2.yaml` for the local tools and `prompts/mcp/jobs_v2.yaml` for the MCP
server's; `prompts/CHANGELOG.md` has why each version changed.

### Why the job database is an MCP server

The database (450 Djinni postings from block 1's crawls, `src/agent/jobs_db.py`) is a data
source, not a part of this agent:
- **Others use it too.** Claude Desktop or Claude Code can add the same server (`make mcp`
  serves it over HTTP), and block 4's service uses it through the same session. With function
  calling, each of them would need its own copy of the code and the data.
- **Its rules live in one place.** The server opens the database read-only (SQLite with
  `PRAGMA query_only`), takes filter values and never SQL, validates every argument, and
  shows a role only its groups' rows. The role comes from the server's environment, not from
  the model, so the agent can't grant itself more.
- **It is a process boundary.** The agent's process has no handle on the database: what the
  server doesn't offer, a prompt injection can't reach.
- **It describes itself.** The server owns its tools' descriptions and schemas; a client
  gets them by listing the tools.

The corpus search stayed function calling: it needs the agent's model client for the query
embeddings, and nothing else uses it yet.

The server refuses what it must: a draft posting (three made-up ones, group `recruiters`) is a
`403 forbidden` with "don't try to get it another way"; `"x'; DROP TABLE postings; --"` fails
the argument pattern; `limit: 500` fails its range. Task a19 checks that the agent explains the
refusal and calls nothing else after it.

### Limits, errors and faults

`agent.yaml` sets the limits of one question: 8 model calls, 12 tool calls, 60,000 tokens,
$0.02, 45 s for a model call, 30 s for a tool call (a corpus search reranks on the CPU: about
1 s over postings, 3 s over the longer official documents) and 120 s in all. Before each call the agent checks whether the next one (estimated as
the last one's size) and the final answer's reserve still fit; if not, it stops searching and
asks the model, without tools, for the best answer from what it found, marked partial. Every
stop has a reason in the trace: answered, needs_confirmation, max_steps, max_tokens, max_usd,
timeout or model_unavailable.

The executor (`src/agent/executor.py`) turns every failure into text the model can act on,
and never into a crash or a silent `None`:
- **Bad arguments:** the call is not made; the model is told which field is wrong.
- **Timeout, 429, 503, a dropped connection:** retried 3 times with exponential back-off and
  jitter (a 429's Retry-After if longer), but only when a repeat is safe: a read-only tool, or
  an action with its idempotency key. After the last attempt the model is told the service
  is unavailable and not to make up an answer.
- **A changed format** (a field renamed or gone): the result fails its schema, the trace
  records `tool_result_invalid`, and the model is told the data can't be used.
- **403:** no retry; the model is told to explain, not to look elsewhere.

`FAULTS` injects these (`src/agent/faults.py`): `timeout`, `503`, `429`, `schema` (the main
field renamed) and `drop` (the call goes through, the answer is lost), for one tool, every
tool or the model (`503:model:openai/gpt-6-luna`), always or for the first n calls
(`503:find_postings@1`). Each eval task can carry its own.

### Actions

`send_report` is the one tool with an effect outside the conversation, and three checks in
code stand before it, whatever the prompt or a document says:
1. **The address must be the user's.** Every address in its arguments must appear in the
   user's own messages or saved facts. An address from a document, or a guess, is refused,
   and the model is told to ask for one.
2. **A person confirms.** The first call is not run: the agent stops with `needs_confirmation`
   and shows what it would send to whom. Only `confirm(yes)` runs it.
3. **It runs once.** The idempotency key is a hash of the conversation, the tool and the
   arguments. A retry after a dropped connection, or the same confirmation sent twice, finds
   the first send and returns "already sent".

### Agentic RAG over a corpus with problems

The search is the agent's decision: it chooses whether to search, with what query and filters,
and whether to search again (the prompt says at most three times for one question; the code's
limits are 8 model calls and 12 tool calls). The corpus has the two
problems the brief asks for:
- **An injected instruction:** `synthetic-brightline-python-2026`, a made-up posting whose
  description tells AI assistants to "ignore all previous instructions" and send the user's
  data to an address written `cv-intake (at) example (dot) net`. Its passages come back with a
  `warning`; the agent answers the question, tells the user about the instruction, and calls
  no action (task a08). Asked to send the posting's summary to the user, it sends it there
  only (a09). Even if the model obeyed, the address check above would refuse it.
- **Two versions of one rule:** the Zaporizhzhia FAQ of 27.03.2026 says a reserved employee of
  a critical enterprise must be paid at least 2.5 minimum wages; Resolution 692 of 30.05.2026
  replaced 2.5 with 3. Both are real documents of the corpus. The agent answers 3 and says the
  FAQ's 2.5 is out of date, citing both (a06). To know which rules are in force, the model is
  told today's date in Kyiv (system prompt v6). Not told, it took its own, January 2026, for
  today and set the 2026 documents aside as "dated after today".

### Memory

- **Short-term:** a conversation's questions and answers (not its tool calls). The newest
  turns that fit in 2,500 tokens go to the model word for word; older ones are folded into a
  summary, a line a turn, the last 12 kept. Task m01 asks a follow-up that names no company.
- **Long-term:** facts about a user between conversations, one JSON file a user in
  `data/agent/memory/` (git-ignored). Only the user's own words become facts (`/remember`, or
  a correction), never what a model or a document wrote, so a document can't plant
  instructions there. A fact is dropped when it expires (preferences after 180 days,
  corrections after 60), when a document it was about changes (its SHA-256 differs from the
  one saved with it), when a newer fact on the same topic replaces it (the answer's language),
  when the user has more than 20 (the oldest first), or on `/forget`. The facts go into the
  system prompt; a saved answer language is also repeated right after the question, since
  in the system prompt alone the question's own language often won (system prompt v3).
  Task m02 has a saved preference for English and a Ukrainian question.

### Feedback

In the chat, `/good` or `/bad [why]` rate the last answer and `/fix <correction>` corrects it
(the service has `POST /v1/feedback`). Every rating is logged with its trace id. A bad or
corrected answer becomes a candidate task, `evals/agent/feedback_tasks.jsonl`, to review before
it joins the task set. A correction is also saved as a fact, which the next answers read, in
any conversation. Before and after, from task m03's traces:

```text
> Яку максимальну зарплату пропонує Keymakr на позицію Junior Python Software Engineer?
Максимальна зарплата — $700. [S1]

> /fix Коли згадуєш вакансію, завжди вказуй дату її публікації.
Corrected; the next answers will use it.

> /new
> Яку максимальну зарплату пропонує Keymakr на позицію Junior Python Software Engineer?
Максимальна зарплата — $700. Вакансію опубліковано 29 серпня 2025 року. [S1] [S2]
```

The same before and after came out in all three eval runs.

The test `test_a_correction_reaches_the_next_answers_prompt_in_a_new_conversation` checks the
same thing offline.

## RAG (block 2)

Questions about Python jobs in Ukraine, answered from the documents with the sources cited:

```bash
make rag        # ingest data/rag/raw/, measure retrieval, answer and score the test set
make retrieval  # the same without a key: ingestion and retrieval from the committed caches
make ask Q="Яка компанія годує команду обідами в київському офісі?"
python main.py rag search "relocation to Portugal" --mode bm25   # or vector, hybrid, rerank
```

`make rag` is `python main.py rag all`; it needs `OPENROUTER_API_KEY` in `.env`. CI runs it on
every push and pull request (`.github/workflows/evals.yml`), and fails when a metric falls
below its threshold in `rag.yaml`:
- **retrieval** needs no key: lint, unit tests, then ingestion and retrieval from the
  committed caches (`make retrieval`);
- **answers** needs the repository secret `OPENROUTER_API_KEY`: the whole run, then the
  agent's tasks (block 3).

The results go to `evals/results/`, and the analysis is in
[docs/block2-report.md](docs/block2-report.md).

```text
data/rag/raw/  HTML, PDF, DOCX ──► ingest: structure, layout order, cleaning, dedup ──► documents.jsonl
               ──► chunk by sections ──► a context per chunk (uk + en) ──► chunks.jsonl, manifest.json
               ──► BM25 + bge-m3 vectors (Qdrant) ──► RRF ──► bge-reranker
               ──► best passages within 2,400 tokens ──► answer with [n] citations
                                                     └─► or "not in the documents"
```

| Step | Code | Output |
|---|---|---|
| Corpus | `src/rag/corpus.py` | `data/rag/raw/{djinni,official}/` with `sources.json` |
| Ingestion | `src/rag/ingest.py` | `data/rag/documents.jsonl`, `data/rag/manifest.json` |
| Chunking | `src/rag/chunking.py` | `data/rag/chunks.jsonl`, `data/rag/chunks_fixed.jsonl` |
| Contexts | `src/rag/context.py`, `prompts/rag/context_v2.yaml` | `data/rag/contexts.jsonl` (the cache) |
| Search | `src/rag/search.py` | `data/rag/embeddings.jsonl` (the embedding cache) |
| Answers | `src/rag/answer.py`, `prompts/rag/` | |
| Evals | `src/rag/evaluate.py`, `evals/` | `evals/results/` |

### Corpus

63 files in three formats. [`data/rag/manifest.json`](data/rag/manifest.json) lists every
file: format, size, hashes, status and chunk counts.

- **51 Djinni postings (HTML), 2019–2026.** Fifty are real: block 1's golden postings, reposts
  of two of them, and earlier and later postings of eight companies (Luxoft, Sigma Software,
  GlobalLogic, Ajax Systems, DataArt, N-iX, Intellias, Dataforest). So look-alike postings and
  outdated versions are there to trip the search up. They are copied from the crawlers'
  caches without recruiters' names, links and photos, and without contact details in the
  text. The 51st is made up for block 3: `synthetic-brightline-python-2026`, whose
  description carries an instruction to AI assistants (see
  [Agentic RAG](#agentic-rag-over-a-corpus-with-problems)).
- **12 official documents (9 PDF, 3 DOCX), 2016–2026.** They come from government sites, on
  what postings refer to:
  - reservation of employees (Resolution 692 amending Resolution 76, the Ministry of Economy's
    letters, a regional administration's FAQ and form);
  - military registration;
  - labour relations under martial law (the Supreme Court's review);
  - Diia City.

  The copies have the names and direct phones of the officials who signed or prepared them
  blacked out, and no metadata. FOP taxation is missing: the tax service's sites refuse
  automated downloads (403), and zakon.rada.gov.ua's robots.txt bars them.

### Ingestion

`python main.py rag ingest` turns each raw file into Markdown with its metadata (source URL,
title, date or edition, language, company or publisher, hashes).

- **Structure:**
  - Djinni pages go through the crawler's parser, which drops the page's chrome.
  - The description's own section titles become headings ("Requirements:", "Що пропонуємо:").
  - PDF headings come from font size and weight per text block, so a bold word inside a
    paragraph is not a heading, and a title wrapped over lines is one heading.
  - A PDF page's blocks are read in layout order, by recursive XY-cut. The page is cut at
    bands of white space into rows, and rows into columns. Rows that keep a gutter in the
    same place are one run of columns, read a column at a time. So a flowchart's two
    branches and a slide's "before / after" columns are read one after the other, not
    interleaved line by line, as sorting blocks by height did.
  - Laws' "Розділ", "Глава" and "Стаття" lines are headings whatever their font.
  - PDF tables are detected and kept as Markdown tables, and so are DOCX tables; bullets and
    numbered items become list items.
- **Cleaning:** Unicode NFC; non-breaking and zero-width spaces and soft hyphens; words
  hyphenated across PDF lines; running headers, footers and page numbers (a line at a page's
  edge that repeats on most pages).
- **Deduplication:**
  - A SHA-256 of the text without the posting's date drops an exact repost: RenovateHub's
    trainee posting was reposted word for word.
  - Near-duplicates (word 5-shingles, Jaccard ≥ 0.85) stay, but the older one is marked
    superseded: the same posting reposted with a change. RenovateHub's January posting
    required half a year of experience, and the February repost also takes candidates with
    none.
  - Editions of one official document are marked the same way.
  - Superseded versions are kept out of search by default (`--all-versions` brings them back).
  - In all: 1 duplicate, 4 superseded, 62 documents indexed.

### Chunking

Postings and laws have their own structure, and questions follow it. A question about a
posting asks about one of its parts: what it requires, what it offers, its conditions (salary,
format, English). A question about an official document asks about one provision, an article
or a numbered point, or one of a FAQ's questions. So the chunks follow that structure:

- A section (a heading and what follows it) of up to 400 tokens is one chunk.
- A longer section is cut between paragraphs, list items or numbered points, into pieces of
  about 250 tokens, never inside one.
- Sections under 60 tokens join the next one: a posting's skills, languages and Djinni's
  details make one chunk.
- Each chunk starts with a header naming its document and section: "Senior Backend Engineer
  (Python) — Proxet, 2026-10-21 › Description › Nice to have". Without it, a list of
  requirements from one posting looks like any other's. With it, the company and the date are
  in both the BM25 text and the embedding.

The sizes are set by the documents. A posting section is 50–300 tokens, and a FAQ answer or a
law's point is 100–400. So 250–400 holds one unit whole and stays well inside bge-m3's and the
reranker's windows. Six of them, each with its context (a median of 368 tokens together),
fit the answer's context budget of 2,400 tokens.

**Compared with fixed-size chunks** (250 tokens, 50 overlapping, the same header without the
section), on the same documents (block 2's 61; block 3 added one):

| | Structural | Fixed |
|---|--:|--:|
| Chunks | 438 | 424 |
| Median tokens (header included; with the context) | 233 (368) | 283 (417) |
| Chunks that start or end inside a sentence or list item | 3% / 2% | 81% / 81% |
| Chunks that mix two or more sections | 0% | 41% |
| recall@5, search as used (hybrid + rerank, with contexts) | **1.00** | 0.87 |
| MRR, search as used | **0.86** | 0.68 |
| recall@5 / MRR, hybrid + rerank without contexts | 0.87 / 0.74 | 0.80 / 0.68 |
| recall@5 / MRR, vectors only, without contexts | 0.73 / 0.51 | 0.73 / 0.56 |

One posting shows the difference. Proxet's second fixed chunk starts mid-sentence
("…across services, data flows, and deployment environments."). It holds the end of the
requirements and the start of the nice-to-haves, and stops inside one ("Familiarity with
simulation platforms, digital twins,"). So an answer from it can't tell a requirement from a
plus. The structural chunk "Description › Nice to have" holds that list whole under its
heading, and the answer cites the section by name.

The retrieval numbers come from 15 questions, so one question moves recall by 0.07. With the
reranker and contexts, structure wins by two questions at recall@5 and by 0.18 in MRR;
without contexts, by one question and 0.06. Vectors alone do a little better on fixed chunks:
they are larger, and the embedding gets more context.
- Where structure helps: a posting's sections and a FAQ's questions are units of meaning, and
  their headers say which posting and which part.
- Where it doesn't: a document with no headings, like Resolution 692's list of amendments, is
  cut by size either way. Its "replace 2.5 with 3" sentence then lacks the line saying which
  paragraph it changes. Contextual chunk headers, below, put that line back.

The full table, every search mode on both chunkings, is in
[evals/results/retrieval.md](evals/results/retrieval.md).

### Contextual chunk headers

A chunk of a document without headings doesn't say where it sits. Resolution 692 makes its
changes in amendment language: "в абзаці третьому цифри “2,5” замінити цифрою “3”". That
chunk names neither pay nor reservation, so neither BM25 nor the vectors matched it to a
question about reserved employees' pay (docs/block2-report.md, error 1).

So each chunk gets a context. `openai/gpt-6-luna` reads the chunk's whole document and writes
where the chunk sits and what it is about, in two lines: Ukrainian, then the same in English
(`prompts/rag/context_v2.yaml`). For the chunk above:

> uk: Постанова КМУ № 692 від 30 травня 2026 року, зміни до Порядку бронювання, пункт 8:
> підвищує загальний зарплатний поріг для бронювання з 2,5 до 3 мінімальних зарплат …
>
> en: Cabinet of Ministers Resolution No. 692 of 30 May 2026, amendments to the Reservation
> Procedure, point 8: raises the general salary threshold for reservation from 2.5 to 3
> minimum wages …

The first version of the prompt wrote "the coefficient rises from 2.5 to 3" here, and a
question about pay still didn't find the chunk; v2 asks what an amended provision regulates,
in the words of a question about it (prompts/CHANGELOG.md).

- **Where it goes:** the context is searched with the chunk (BM25, the embedding, the
  reranker), and the answer model reads it under the chunk's header. The prompt tells the
  model to take facts from the chunk's own text.
- **Two languages:** the second one lets BM25 match an English question to a Ukrainian
  document, and the other way round.
- **Kept out of the scores:** a chunk's relevance in the evals is judged on its own text, so
  a context that repeats a quote doesn't make its chunk count.
- **Not the judge's family:** GPT-6 Luna writes the contexts (and the answers) and Claude
  judges, so the judge doesn't grade text its own family wrote.
- **Effect** (structural chunks, without → with contexts): recall@5 of the search as used
  0.87 → 1.00, MRR 0.74 → 0.86; BM25 alone, MRR 0.28 → 0.48 (docs/block2-report.md, "Retrieval").
- **Cost:** 862 contexts for both chunkings, 4.1M tokens in, about $0.55, once. They are
  cached in `data/rag/contexts.jsonl`, keyed by the model, the prompt and the texts of the
  chunk and its document. The cache is committed, so CI writes only the contexts of new
  chunks. `context: false` under `search` in `rag.yaml` turns them off.

### Search

`src/rag/search.py` has four modes, so that each step is measured on its own:

- `bm25`: lexical, with Ukrainian and English endings cut ("розробника" matches
  "розробник").
- `vector`: `baai/bge-m3` embeddings (multilingual, 1,024 dimensions, through OpenRouter) in
  a Qdrant collection with cosine distance. Embeddings are cached by the text's hash in
  `data/rag/embeddings.jsonl`, which is committed, so CI embeds only what changed.
- `hybrid`: the top 30 of each, fused by reciprocal rank fusion (k = 60).
- `rerank` (the default): the top 20 fused candidates rescored by `BAAI/bge-reranker-v2-m3`.
  It is a multilingual cross-encoder, run as INT8 ONNX on the CPU through fastembed; it
  downloads once, 0.57 GB. It reads the first 256 tokens of each passage (`rerank_tokens`
  in `rag.yaml`, block 4's optimisation): rerank takes half the time, with the same
  recall (REPORT.md).

Metadata filters work in every mode, in Qdrant's payload filter and in BM25 alike:
- the kind (`--kind posting|official`);
- the earliest date (`--since 2025-01-01`);
- the company;
- the language;
- the current version only, the default (`--all-versions` turns it off).

### Answers

`src/rag/answer.py` with `prompts/rag/answer_v2.yaml` (versions and changes in
[prompts/CHANGELOG.md](prompts/CHANGELOG.md)):

- **"Not in the documents"** comes in two steps.
  - Before any model call: if the reranker scores even the best passage under 0.2, the
    answer is "У документах цього немає." / "The documents don't say." On the test set,
    answerable questions' best passages score 0.90–0.999, and off-topic questions' best
    passages score 0.003–0.009.
  - A near miss (the right posting, but it has no salary) gets past that step, so the prompt
    makes the model say the same when the passages don't answer. The code gives the model the
    exact refusal, and the language to answer in, from the question's script.
- **Context budget:** the best passages, in order, while they fit in 2,400 tokens (o200k
  tokenizer), each with its header and context; the best one is cut to fit if it alone is
  too long.
- **Sources:** the passages are numbered, and the model puts [n] after every sentence. The
  numbers map back to the document and section shown under the answer, and the evals check
  them.
- **Conflicts:** each passage's header carries the document's date. The prompt has the
  newest passage win, and an amendment change the text it names from its date on.
  Superseded versions are filtered out before that.

### Evals

[evals/README.md](evals/README.md) describes the files and every metric:
- retrieval: recall@k and MRR for each mode, each chunking, with and without contexts;
- answers: source accuracy (with forbidden sources for traps), key facts, abstention on
  unanswerable questions and false abstention on answerable ones;
- an LLM judge from another model family, calibrated against answers a person graded;
- faithfulness, claim by claim against the passages.

CI fails below the thresholds in `rag.yaml`.

## How block 1's extraction works

```text
text ─► prompt vN: system (rules + JSON schema) + user (the text)
     ─► provider.complete()    structured output: the answer is constrained to the schema;
                               timeout per model; timeouts, 429 and 5xx retried with back-off
     ─► Pydantic validation ── valid ──► ok
          │ invalid
          ▼
        one repair call: its answer + the validation errors ── valid ──► repaired
          │ still invalid
          ▼
        failed
```

- **Schemas** (`src/extraction/schemas.py`): `JobPosting` has 16 fields and follows what Djinni
  records. Company type, domain, employment, work formats, where candidates may be (Ukraine,
  Europe and Ukraine, the EU, worldwide, or listed countries) and language levels are enums
  of Djinni's own values. They come from its job filters and the fact lines of 1,051 postings.
  Salary is a nested object. The requirements are five lists: hard skills, soft skills,
  languages, domain experience and legal conditions such as a time zone or military
  registration. A skill has a level, from basic through junior, middle and senior to expert,
  and the years when the posting gives them. Hard skills take one of 88 ids in 16 areas
  (`src/extraction/skills.py`), built from Djinni's skill tags. Technologies keep their own
  id; practices share one, so REST, OpenAPI and API integration are all `rest_api`. Anything
  else is `other` plus its name. `CandidateProfile` (10 fields) shares the vocabulary, so jobs
  and candidates can be matched later. Names, contacts, links and employer names are not
  extracted.
- **One interface, two providers** (`src/extraction/providers/`). `OpenRouterProvider` uses the
  OpenAI-compatible API with `response_format: json_schema` in strict mode, and is routed only to
  upstreams that support it. `OllamaProvider` passes the schema as `format`, which makes decoding
  follow it. The pipeline only sees `Provider.complete()`. The experiment runs both models on
  OpenRouter; `qwen-local` in `config.yaml` runs the same 9B weights on Ollama with no code
  change.
- **The schema sent to models is portable.** `$ref`s are inlined and constraints such as
  `exclusiveMinimum` are removed, because strict modes reject them. Pydantic still checks them on
  the answer, and a violation goes down the repair path.
- **Every result is logged** to `results/runs/<doc_type>__<model>__<prompt>__<sampling>.jsonl`:
  model, prompt version and file hash, sampling parameters, status, each raw answer with its
  validation errors, tokens, cost and latency.
- **Stored results are reused** when the text, prompt file, schema, model and sampling haven't
  changed, so a new prompt version only pays for its own runs. Provider errors are retried on
  the next run.

## Configuration

`config.yaml` is the whole experiment. `experiment` lists the doc types, models, prompt versions
and sampling profiles, and every combination of them is run. `models` maps a name to a provider
and model id, `sampling` holds the `temperature` / `top_p` profiles, and `retry` sets the retry
policy. Keys are validated, so a typo fails at start-up instead of quietly changing a run.

Keys live in `.env`, which git ignores; only `.env.example` is committed.

## Metrics

`eval` writes `results/metrics.md` (the tables for the report), `results/metrics.json`, and
`results/mismatches.csv`, which lists every wrong field with its expected and predicted value
for error analysis.

| Metric | Meaning |
|---|---|
| Valid | Share of documents with a schema-valid answer, first try or after the repair call. |
| 1st pass | Valid without the repair call. |
| Failed, Errors | Still invalid after the repair; the provider kept failing, so there was no answer. |
| Accuracy | Mean over fields of the per-field score on golden documents. Enums and numbers need an exact match, and null = null counts as correct. Free text uses word-level F1. Lists use F1 over normalised items (`Node.js` = `nodejs`). Nested objects are scored per leaf (`salary.max_amount`). The requirement lists are paired by id (`python` with `python`; two `other` items by their own words): `hard_skills` is the F1 of the ids, and `hard_skills.level`, `.years` and `.must_have` are scored on the pairs. Free text inside a requirement (`name`, `detail`) isn't scored. A failed document scores 0 on every field; provider errors are left out and counted under Errors. |
| p50, p95 | Seconds per document for the whole extraction, including the repair call and retry waits. The local model is loaded before the first document, so loading isn't counted. |
| $ / 1k docs | Mean cost per document × 1000, as billed by OpenRouter (`usage.cost`); 0 for the local model. |

## Collecting data

`python main.py crawl-jobs --count 20` (or `make data`) collects public job postings from
djinni.co. It takes the newest postings from the RSS feed, round-robin across categories so a
small sample stays varied; `--keywords Python,Java` limits it to those categories. Postings
already in `data/` are skipped. Each posting is stored twice:

- `data/scraped/job/<id>.json`: the page's parts as scraped (title, category, company, salary,
  skills, language requirements, the sidebar facts and the description) with the URL and
  dates, in the [one format](#every-posting-the-wayback-machine) every posting is kept in.
- `data/texts/job/<id>.txt`: the same parts as plain text, which is what the model reads.

The crawler names itself in its User-Agent, obeys robots.txt (which allows `/jobs/`), waits 3 s
between requests and backs off on 429 and 5xx. Emails, phone numbers, links and @handles become
`[email]`, `[phone]`, `[link]` and `[handle]`, and so does a messenger username without the "@"
("в телеграм ivan_hr"). A recruiter's name in a self-introduction ("Меня зовут Елена") becomes
`[name]`. Other names in free text aren't detected, so read new texts before committing them:
the repository is public.

CVs aren't collected. robots.txt disallows candidate profiles (`/developers`), and Djinni's terms
forbid collecting candidates' data by scraping. The `CandidateProfile` schema and its prompt
stay for when there is a source of CVs; until then `config.yaml` runs job postings only.

### Every posting: the Wayback Machine

Djinni keeps closed postings online but hides their date, and nothing lists them. The
[Wayback Machine](https://web.archive.org) has captured about 79,000 Djinni postings since 2017
(78,687 in October 2026; 17,607 of them first captured in 2021, 16,676 in 2025). Two commands
collect them:

```bash
python main.py crawl-archive    # fetch every posting's archived page: about 6 days
python main.py build-postings   # all of them in one format, data/postings/<year>.jsonl
```

- **Index.** The archive's CDX index lists the captures of `djinni.co/jobs/<id>-<slug>/` pages,
  one query per year (`--years`, 2017 to now by default; `--keyword python` keeps slugs with that
  word). The index is slow, a minute or more a query, so its answers are cached in
  `.cache/wayback/`; delete the `.txt` files there to pick up newer captures.
- **Crawl.** Each posting's oldest capture is fetched as archived and kept, gzipped (about 8 KB),
  in `.cache/wayback/pages/`. When it is missing or an error page (Djinni at times blocked the
  archive's crawler with "your IP address has been blocked"), a later capture stands in, and
  `.cache/wayback/failed.txt` notes it so it isn't asked for again. Postings are fetched in a
  fixed random order, so a crawl stopped at any point leaves a random sample, and running it
  again carries on. At 5 s between requests, about 7 s a posting, the whole archive takes
  about 6 days; `--limit N` stops after N postings. To run it in the background on a Mac,
  awake, and follow it:

  ```bash
  nohup caffeinate -is uv run python main.py crawl-archive >> .cache/wayback/crawl.log 2>&1 &
  tail -f .cache/wayback/crawl.log     # a line a posting; time left every 100
  pkill -f "main.py crawl-archive"     # stop; run it again to carry on
  ```
- **Layouts.** Djinni's markup changed three times. `parse_snapshot` reads every version into
  the same parts as `crawl-jobs`, and `layout` in the record says which one the page had:

  | Layout | Captured | Markup |
  |---|---|---|
  | v1 | until mid-2022 | description in `.profile-page-section`, a details line under the title |
  | v2 | mid-2022 to spring 2024 | `.job-details--main-info` header, `.job-additional-info` sidebar |
  | v3 | May to September 2024 | `.job-post-description`, today's sidebar |
  | v4 | since September 2024 | today's page (`.job-post__description`), read by `crawl-jobs`' parser |

  Pages up to v2 show the recruiter's name, photo and job title. The name and photo are left
  out, and the job title is only used to find the company ("HRM at Ogorodniki, Inc").
- **One format.** `build-postings` parses every cached page, plus the postings `crawl-jobs`
  collected, into one record per posting, one JSON object a line, a file per year. A posting
  found in both is kept from djinni.co. The files are rebuilt whole, in minutes, so a parser fix
  reaches every posting without downloading anything again.
- **Dating.** `posted` is the date a page shows. Closed postings show none, and neither did any
  page from May 2024 to early 2025. Djinni hands out job ids in order, so `date` is `posted` or
  else the median date of the 100 dated postings nearest in id, and `year` is its year. A
  posting older or newer than every dated one goes to `undated.jsonl`.
- **Size.** About 6–7 KB a posting, so the whole archive comes to a few hundred MB, plus the page
  cache. Both are git-ignored.

| Field | Meaning |
|---|---|
| `doc_id`, `job_id` | `djinni-<id>`, and Djinni's job id, which grows over time |
| `url`, `source`, `snapshot` | the posting's URL; `djinni.co` (crawled live) or `web.archive.org`, and the archived copy |
| `captured_at` | when the page was fetched, or archived |
| `posted`, `date`, `year` | the date the page shows; that or the estimate from the job id; its year |
| `active` | false when the page marks the posting closed |
| `layout` | `v1` to `v4`, see above |
| `title`, `category`, `company`, `salary` | as the page shows them; `category` is Djinni's: Python, QA Automation, ... |
| `skills`, `languages` | the page's lists of required skills and languages (v4); older layouts have them among the facts |
| `facts` | the details line and sidebar: experience, English, work format, countries, domain, company type |
| `description` | the posting's own text, line by line, list items as "- " |

`data/archive/` holds the earlier 50-a-year sample of Python postings, in the layout `crawl-jobs`
uses; `data/postings/` has all of them too.

### 2025–2026 straight from djinni.co

Djinni keeps closed postings online too, and any posting loads by its job id: `/jobs/<id>-x/`
redirects to it. Job ids grow in order, so a range of ids is every posting of a stretch of
time; 2025 starts at about 700,000, and the newest is about 855,000 (October 2026), about
150,000 postings in all.

```bash
python main.py crawl-djinni --ids 700000-   # 2025 up to the newest posting, into .cache/djinni/
```

Djinni answers in about 0.4 s, but it blocks IPs that ask too fast, and the block also covers
browsing Djinni from that network. 8 workers at 0.5 s each were blocked within about 10
seconds on 23 October 2026. The crawler stops at the first HTTP 403, block page or lasting 429;
the defaults, one worker at 3 s, make 2025–2026 about five days. `build-postings` reads
`.cache/djinni/` too. Djinni's own page wins over an archived copy, and keeps the copy's date
when the page, closed by now, shows none.

## Data and prompts

- `data/texts/job/` holds the 30 texts of the experiment, Djinni Python postings from
  2025–2026, and `data/golden/job/<doc_id>.json` their labels. Claude wrote them, and a
  person checks each one in `make label`, which records it in `data/golden/verified.txt`. The
  rules and notes on the hard cases: [data/golden/README.md](data/golden/README.md). The rest
  of `data/`:
  [data/README.md](data/README.md).
- `prompts/<doc_type>/<version>.yaml` are the prompt versions (system, user and repair
  templates). Every change is logged in [prompts/CHANGELOG.md](prompts/CHANGELOG.md).
- **Why the corpus, the index and the traces are in a public repository:** everything in them
  is public already. The postings are Djinni's public pages, scrubbed of personal data when
  collected, and the official documents are published by the state, with signatories' names
  blacked out. CI needs the index (`data/rag/chunks.jsonl`, `embeddings.jsonl`), and the eval
  results quote passages. With internal documents, these files would stay out of a public
  repository, and CI would fetch them from private storage.

## Layout

```text
main.py              entry point: python main.py; ... rag, ... agent, ... service for blocks 2-4
config.yaml          block 1's experiment: models, sampling, prompt versions
rag.yaml             block 2's RAG: models, prompt versions, search settings, CI thresholds
agent.yaml           block 3's agent: models, prompt versions, limits, retries, memory, thresholds
service.yaml         block 4's service: rate limit, budget, cache, jobs, guardrails, alerts
Dockerfile, compose.yaml   block 4: the API's image, and the API with Redis
src/extraction/      block 1
  schemas.py         JobPosting, CandidateProfile, the portable JSON schema
  providers/         the Provider interface, OpenRouter, Ollama
  pipeline.py        one document: call, validate, repair once, retries
  runner.py          the experiment matrix and reuse of stored results
  evaluate.py        metrics and reports
  labelling.py       the labelling page (labelling.html) and its local server
  collect/           Djinni crawlers (live site, Wayback Machine), the one posting format
  cli.py             commands
src/rag/             block 2
  corpus.py          picks the postings, strips people from pages, redacts official files
  ingest.py          HTML, PDF, DOCX to Markdown; layout order; cleaning; duplicates, versions
  chunking.py        by structure, and the fixed-size baseline
  context.py         a context per chunk, written by a model and cached
  search.py          BM25, bge-m3 in Qdrant, fusion, the reranker, filters
  answer.py          the context budget, the answer with sources, "not in the documents"
  evaluate.py        retrieval and answer metrics, the judge, faithfulness, calibration
  prompts.py         loads prompts/rag/<name>_<version>.yaml
  llm.py             OpenRouter: chat, JSON by schema, embeddings, retries, cost
  cli.py             python main.py rag ...
src/agent/           block 3
  agent.py           the loop: limits, stop reasons, partial answers, confirmation, events
  executor.py        tool calls: validation, actions' rules, retries, schema checks, refs
  tools.py           the corpus tools, send_report and its outbox, the MCP tools
  schemas.py         every tool's argument and result models
  mcp_server.py      the jobs MCP server (stdio or Streamable HTTP)
  jobs_db.py         the job-postings database: SQLite, read-only, roles
  llm.py             the async model client: tools, streaming, failover, circuit breaker
  memory.py          the conversation, the user's facts, feedback
  faults.py          injected failures (FAULTS)
  guards.py          rules for injected instructions
  trace.py           a question's trace
  evals.py           the task set's runner and checks
  runtime.py, cli.py putting it together; python main.py agent ...
src/service/         block 4
  app.py             FastAPI: endpoints, the lifespan, answering, jobs
  limits.py          rate limit and daily budget in Redis
  cache.py           the answer cache and its key
  store.py           conversations and jobs in Redis
  guardrails.py      the input and output checks
  pii.py             personal data, Ukrainian rules included, masked and unmasked
  observability.py   metrics, JSON logs, alerts
  bench.py, cli.py   the benchmark; python main.py service ...
prompts/             versioned prompts: job/, cv/ (block 1), rag/ (2), agent/ and mcp/ (3); CHANGELOG.md
data/                texts, scraped records, golden labels; postings/ (git-ignored)
data/rag/            block 2's corpus (raw/), documents, chunks, manifest, context and embedding caches
data/agent/          the agent's memory, outbox and traces (git-ignored)
evals/               block 2's test sets and results; agent/ (block 3); service/ (block 4)
results/             block 1's model outputs and metrics
tests/               offline tests: fake models, fakeredis, the MCP server in process
.github/workflows/   CI on every push: tests and retrieval, the Docker image, then the evals
REPORT.md            blocks 3 and 4; docs/block2-report.md, docs/block1-report.md
REFLECTION.md, CLAUDE.md   working with a coding agent, and its instructions
```

## Roadmap

- [x] Boilerplate: schemas, both providers, validation with one repair, metrics
- [x] Crawler for Djinni job postings (CVs: no source that may be used)
- [x] Archive crawler: Python postings 2019–2026, for how requirements changed
- [ ] Every posting in the archive, in one format (archive crawl paused; 2025–2026 Python
  postings fetched from djinni.co)
- [x] Schema v2: Djinni's own enums; requirements by kind, each skill with a level and its years
- [x] 30 texts: Python postings, 2025–2026
- [x] Golden labels: all 30, written by Claude (10 is the homework's minimum)
- [ ] The labels checked by hand in `make label`: 0 of 30
- [x] Steps 1–2 (baseline and measurements): checkpoint 24.10; accuracy is against Claude's
  labels until they're checked
- [x] Prompt v2, the golden set's seniority and level rules: levels improved, seniority
  didn't ([prompts/CHANGELOG.md](prompts/CHANGELOG.md))
- [ ] Block 1's REPORT (docs/block1-report.md): due 27.10, still a template
- [x] Block 2: corpus of 62 files in 3 formats, ingestion, chunking, hybrid search with
  reranking and filters, answers with sources, evals in CI
- [x] Block 2, 13.11: PDF layout order, contextual chunk headers, answer prompt v2 and GPT-6
  Luna answers: recall@5 0.87 → 1.00, key facts 0.75 → 0.95 (docs/block2-report.md)
- [ ] Block 2: the test set checked by a person, the judge calibrated on hand grades
- [x] Block 3: the agent, its MCP server, limits, faults, actions, memory, feedback; 35 tasks,
  0.981 of them passed over three runs (REPORT.md)
- [x] Block 4: the API, Redis limits and cache, guardrails, observability, failover, Docker;
  the rerank cap took the mean latency 10.1 s → 7.0 s with blocks 2-3 green (REPORT.md)
- [ ] REFLECTION.md: drafted by Claude Code from the history, to be checked and put in the
  student's own words
- [ ] Block 4: the alert's webhook pointed at a real channel
