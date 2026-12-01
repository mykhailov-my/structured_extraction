<!-- Drafted by Claude Code from this project's history (its commits and the session's
transcript). It is the student's reflection: check every episode against what you remember,
and edit it into your own words before submitting. -->

# Reflection: building this project with a coding agent

All four blocks were built in Claude Code (Claude Opus 5.5): I set the goal and the
constraints, read what it produced, and decided; it wrote nearly all the code, tests and
docs. The instructions it worked with are in [CLAUDE.md](CLAUDE.md). Until block 3 they lived in
Claude Code's project memory, as rules it saved when I corrected it; now they are in the
repository.

## Five episodes

### 1. CVs from a dataset I hadn't asked for (block 1, 22 October)

**What I asked:** a crawler for Djinni job postings and for job seekers' CVs.

**What it did well:** it checked first and found that Djinni's candidate profiles may not be
crawled, and it built a polite postings crawler with fixtures and tests
([4befc92](https://github.com/mykhailov-my/structured_extraction/commit/4befc92)).

**What had to be redone:** to fill the gap it added a sampler of CVs from a Hugging Face
dataset. I said no: "no external dataset, just what we've got". The sampler and its CVs were
removed, and CVs stayed a single synthetic example (`data/texts/cv/synthetic-001`).

**Why:** the agent fills a gap with the nearest plausible substitute instead of asking. It
became a rule ("No external datasets") in its memory and now in CLAUDE.md.

### 2. The crawl that got my IP blocked (block 1, 23-24 October)

**What I asked:** every 2025-2026 Python posting straight from djinni.co, and quickly ("why so
long??"). I chose 8 workers at 0.5 s.

**What it did well:** the crawler stopped at the first 403 rather than retrying or rotating
anything, and because every page was cached with an index line, nothing already fetched was
lost ([557925b](https://github.com/mykhailov-my/structured_extraction/commit/557925b)).

**What had to be rewritten:** the defaults went back to one worker; one worker at 1 s then
fetched 823 Python pages the next day. Two bugs came out of the incident: Djinni's "IP blocked"
page had been cached as if it were a posting (now error pages are never cached and are listed
in `failed.txt`), and a page could be cached without its index line if the crawl stopped
mid-request (the line is now written first, under a lock).

**Why:** speed was my choice and the block was my mistake; the agent's part was that the code
failed safely, and the incident showed two bugs no test had.

### 3. Green tests, wrong data (block 1, 24 October)

**What I asked:** a golden set of 30 postings and a page to label them by hand, with the
schema adjusted after I looked at real postings (skills that require a seniority, Djinni's
location values as enums).

**What it did well:** the labelling page, the schema v2 and the five example labels to compare
with mine ([193ed93](https://github.com/mykhailov-my/structured_extraction/commit/193ed93)).

**What had to be rewritten:** the parser. Its fixture tests passed, but the labelling page
showed real records with Djinni's skill-years rows ("Django: 3 years") under languages and the
sidebar's table in the facts. The parser was fixed and the stored records migrated field by
field; the migration was checked to give the same records as re-parsing 28 cached pages.

**Why:** fixtures were written from the pages the agent had looked at; the real layouts varied
more. Since then I read samples of the data, not only the test results.

### 4. Measuring instead of believing (block 2, 12-13 November)

**What I asked:** the RAG with evals in CI, and then "think how else it's possible to improve".

**What it did well:** a before/after for every change, and noticing that two identical runs
of the judge differ by up to 0.06, so configurations were compared over two runs
([dfc6dd5](https://github.com/mykhailov-my/structured_extraction/commit/dfc6dd5),
[088d719](https://github.com/mykhailov-my/structured_extraction/commit/088d719)).

**What had to be rewritten:** the first retrieval questions were too easy (every mode scored
near 1.0, so they measured nothing) and were rewritten as harder ones; the answer model,
Mistral Small, refused a question whose answer was in passage 4 and answered English questions
in Ukrainian, so it was replaced by GPT-6 Luna; the first contextual headers didn't say what
the 2.5 → 3 coefficient measured, so context v2 had to.

**Why:** the first version of an eval is usually too kind to the system that wrote it.

### 5. An honest agent on a broken pipe (block 3, 1 December)

**What I asked:** blocks 3 and 4 from their briefs.

**What it did well:** the MCP SDK installed was 2.x, where FastMCP had been renamed MCPServer,
so the agent's own knowledge was out of date. It probed the installed package with a
throwaway server before writing the real one.

**What had to be rewritten:** the first full run of the 35 agent tasks passed 22. Seven of the
failures said "the search is unavailable" in tasks with no fault injected. The trace showed
why: the cross-encoder loaded lazily inside the first search, under a lock; with six tasks at
once the 20 s tool timeout fired, and the timed-out threads kept the lock. The agent itself
behaved correctly: it said the service was down instead of guessing. The infrastructure was
wrong. It was fixed by loading the model at start-up and giving searches a realistic timeout,
since rerank takes 6 s on this laptop's CPU (that measurement became block 4's optimisation).
The other failures were real: the model asked the job database first about one company's
posting (the tool descriptions v2 say when to use which), a company filter needed the exact
"(synthetic)" name, and the agent declined to start a "check every document" task (the system
prompt v2 says to do what the limits allow).

Then the second and third runs of v2 failed the database tasks: after some point, every call
to the MCP server timed out. The agent's first explanation was the MCP SDK: that cancelling a
call in flight, as the executor's timeout does, broke the session. It wrapped the calls in
`asyncio.shield` on that guess. A ten-line script that reproduced the hang found the real
cause. The server runs each tool call in a worker thread, the threads share one SQLite
connection, and two queries calling the Python function behind the skill filter at once froze
the whole server process. Six parallel calls with a skill filter hung every time; the same
calls without the filter didn't. A lock that lets one query run at a time fixed it, the shield
was taken out again, and a test now fails without the lock (all six calls time out).

**Why:** a failed eval is not always the model's fault. Here the trace, not the pass rate, told
the two apart. And a plausible cause is a guess until it reproduces: the first fix for the hang
was written for a cause that wasn't there.

## How I checked the generated code

- **Tests:** 218 offline unit tests (`make test`) that CI runs on every push. Fakes stand
  in for the models, fakeredis for Redis, and the MCP server runs in process. The agent's
  limits, confirmations, retries and schema checks, and the service's 422, 429, cache keys and
  PII masking, each have a test.
- **A review before the final runs:** reading the service's code again, with its tests green,
  found two holes. The cache kept answers after unmasking them, so a second user whose
  question masked to the same text got the first one's phone number. And the check that a
  report's address is the user's matched substrings, so `user@example.com` passed for
  `reports.user@example.com`. Both are fixed and tested; the cache's test, run before its
  fix, showed the first user's number in the second user's answer (REPORT.md, "Guardrail
  checks").
- **Evals with thresholds:** the RAG (`rag.yaml`) and the agent (`agent.yaml`). They gate the
  CI. The first runs were kept as evidence (`evals/agent/results/first-run-v1/`), so the
  report compares like with like.
- **Traces:** every agent answer has one. The failures in episode 5 were diagnosed from them,
  not from the pass rate.
- **Diffs and data:** I read the diff before each commit, and read samples of the data
  (labels, parsed records, chunks) when something looked too good.
- **Before/after tables** in [REPORT.md](REPORT.md) and [prompts/CHANGELOG.md](prompts/CHANGELOG.md)
  for every prompt, model and setting change.
