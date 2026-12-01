# Working on this repository

Instructions for coding agents (Claude Code reads this file). They were kept in Claude Code's
project memory during blocks 1-2 and are written down here since block 3.

## The project

One course project in four blocks, each built on the last:
1. structured extraction from Djinni job postings (`src/extraction/`, `config.yaml`);
2. a RAG over the postings and official documents on Ukrainian IT work (`src/rag/`, `rag.yaml`);
3. an agent with its own MCP server (`src/agent/`, `agent.yaml`);
4. the agent as a hardened service (`src/service/`, `service.yaml`, `Dockerfile`, `compose.yaml`).

`README.md` explains each part; `REPORT.md` holds the measurements; `REFLECTION.md` the review
of working with a coding agent.

## Commands

- `uv sync`, then `make help` for every target. Python 3.12 through uv; never pip.
- `make test` (offline) and `make lint` before saying a change works.
- Evals cost money: `make rag` (block 2), `make agent-eval` (block 3), `make bench` (block 4).
  Run them when a change can move their numbers, and compare over at least two runs: the
  judge and the agent vary from run to run.

## Rules

- Keys live only in `.env`; the repository has `.env.example`. Never print a key, put one in a
  command line, a log, a test or a commit.
- The homework briefs (the `Домашні завдання ... .pdf` files in the root) stay out of git:
  stage with `git add -A -- . ':(exclude)*Superhuman Docs.pdf' ':(exclude)Домашні*.pdf'`.
- No external datasets: the data is our own Djinni crawls and the official IT-work documents in
  `data/rag/raw/official/`. Anything made up for a test is named `synthetic-...` and says so.
- No personal data in the corpus, fixtures or traces: postings are scrubbed when collected,
  official PDFs redacted (`src/rag/corpus.py`), the service masks PII (`src/service/pii.py`).
- Crawl Djinni gently: one worker, at least a second between requests, stop on a 403 or 429.
  Never work around a block.
- The golden labels in `data/golden/` are the person's to verify: propose labels, never write
  `data/golden/verified.txt`, and never mark eval items verified on your own.
- A prompt or tool description changes as a new version file (`prompts/<part>/<name>_vN.yaml`),
  with an entry in `prompts/CHANGELOG.md` saying what changed, why, and what it did to the evals.
- Tests never touch the network: fake models, fakeredis, the MCP server in process.
- An action with an effect outside the conversation (sending, writing) needs a person's
  confirmation in code, never only in a prompt.
- Commit and push only when asked.

## Style

- Docs in plain English: short sentences, the facts, no sales talk.
- A module's docstring says what it does and why it is built that way; comments explain why,
  not what.
- Ruff, line length 100. Names that read as English.
