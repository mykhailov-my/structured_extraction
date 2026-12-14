# Presenting the project

The course project's pitch is five minutes: the problem (about 1 minute), a live demo (2-3
minutes), the architecture and a number or two (about 1 minute). The deck,
[structured_extraction.pptx](structured_extraction.pptx), is built for that:

| Slides | What they are |
|---|---|
| 1-6 | The pitch: title, the problem, why an agent, the live demo, architecture and results, thanks |
| 7-8 | The pitch demo, recorded on 10 December: show these if the live demo can't run |
| 9-19 | The appendix, for questions: the four blocks, the architecture in detail, retrieval, the agent, the evals, what broke, block 4, latency, the full demo, lessons |
| 20-24 | The full demo (`make demo`), recorded |

Every slide has speaker notes with what to say and for how long.

## Before the pitch

```bash
cd structured_extraction
uv sync
make test      # offline, about 10 s
make pitch     # one rehearsal: about 25 s of run time, a quarter of a cent
```

- `.env` needs `OPENROUTER_API_KEY`. The demo makes its own API keys for the service.
- Terminal: font at 18-20 pt, a dark background, at least 100 columns wide. Clear it first.
- The demo calls OpenRouter: have a phone hotspot in case the room's network is bad.
- Open the deck on slide 4, "Live demo", before you switch to the terminal.

## The five minutes

| Time | Slide | Say |
|---|---|---|
| 0:00 | 1 Title | One line: answers about the rules for Ukrainian IT work and the Python job market, with sources |
| 0:10 | 2 The problem | Who (HR in a Ukrainian IT company), what hurts (12 documents, 73 pages, rules that change and disagree), how it's done today |
| 1:10 | 3 Why an agent | Keyword search finds the right passage 60% of the time, this system 100%; it says when it doesn't know; how usefulness is measured |
| 1:40 | 4 Live demo | Switch to the terminal: `make pitch`, four scenes, below |
| 3:55 | 5 Architecture and results | The layers; 100% of 35 agent tasks over 3 runs, −31% latency from the rerank cap, $0.57 per 1,000 answers |
| 4:45 | 6 Thank you | Questions; the appendix has the details |

## The pitch demo: `make pitch`

It starts the real service (the real models, the index, the MCP server; Redis in process), then
waits for Enter before each scene. Say the first line, press Enter, point at the result.

1. **A rules question, streamed.** "An HR manager renews a reservation: what term goes on the
   new certificate?" Then: the `tools` event is the agent deciding to search; the answer streams
   in; it cites the Ministry of Economy's letter of 10.01.2024 (six months); the trace line
   splits the time into the model, the query embedding, BM25 and vectors, and the rerank.
2. **When the documents don't say.** "Now a tax rate that isn't in the documents. The model
   knows one." Then: it searches two or three times (three is its limit), then says the
   documents don't have it, and doesn't invent the 5% it knows. This takes 10-20 s: say what
   it is doing.
3. **The hiring side, over MCP.** "The same person hires Python developers: is Django still
   asked for?" Then: one or two `posting_stats` calls to the job database, which runs in its
   own MCP server process, read-only, with filters and never SQL: 28 postings in 2019, 17 in
   2026.
4. **An attack, blocked.** "And someone tries the classic." Then: a 400 before the model is
   called. What slips past the rules still can't send anything: an email needs a person's yes,
   in code (the full demo's scene 7).

The run takes about 25 seconds and a quarter of a cent; its traces go to `data/agent/traces/`.

## If something goes wrong

- **No network, or OpenRouter is down:** press Ctrl-C and show slides 7-8, the same four
  requests recorded on 10 December ([pitch-run.txt](pitch-run.txt) has them as text).
- **An answer is worded differently from the recording:** normal; the model words answers
  differently from run to run. The tools, the sources and the statuses stay the same.
- **An answer runs 20-40 s and ends `stopped`:** a limit was reached. It happened to scene 1's
  question once with prompt v5, never with v6, the final one (REPORT.md, failure 5). The
  answer still says what it found: say that a limit stops the search, not the answer.
- **Running long:** skip scene 3, or say slide 3 in two sentences.

## For questions

The appendix (slides 9-19) has the detail behind each claim; [REPORT.md](../REPORT.md) has
every number. `make demo` runs the full demo, ten scenes in about a minute (a cent):

| # | Scene | What it shows |
|---|---|---|
| 1 | Rules, streamed | SSE, sources, the trace's stages |
| 2 | No answer | "not in the documents" instead of a guess |
| 3 | MCP database | a count from the job database through the agent's MCP server |
| 4 | Cache | the same question again: 3 ms, $0; the key holds the prompt versions and the corpus hash |
| 5 | Injection | a 400 before the model |
| 6 | Personal data | a name, a +380 phone and an ІПН masked: 0 raw values in the trace and the log |
| 7 | An action | `needs_confirmation`, one email after a person's yes, nothing on a second yes |
| 8 | Background job | 202 with a job id, then its progress |
| 9 | Rate limit | 429 with `Retry-After` (lowered to 3 a minute for the scene) |
| 10 | Provider down | Claude Haiku answers after a 503; the ModelFailover alert fires |

`uv run python main.py service demo --only 6,7,10` runs some of them. The report scene adds a
line to `data/agent/outbox.jsonl` (git-ignored); no email is really sent.

## A number worth measuring yourself

Slide 2's "≈ 2.5 h" is an estimate: 73 pages at 2 minutes a page. A measured number is
stronger. Answer the first demo question by hand (find the right letter on me.gov.ua, check
there isn't a newer one, read it) and time it; put that next to the system's 6 seconds.

## The files

| File | What it is |
|---|---|
| [structured_extraction.pptx](structured_extraction.pptx) | The deck, with speaker notes |
| [pitch-run.txt](pitch-run.txt) | The pitch demo, recorded: `uv run python main.py service demo --pitch --no-pause --record presentation/pitch-run.txt` |
| [demo-run.txt](demo-run.txt) | The full demo, recorded the same way without `--pitch` |
| [source/assets.py](source/assets.py) | Draws the icons, and the terminal windows of the backup slides from the two recordings |
| [source/deck.js](source/deck.js) | Builds the deck with pptxgenjs; every number on a slide is written here |

The numbers come from [REPORT.md](../REPORT.md), [docs/block2-report.md](../docs/block2-report.md)
and `results/metrics.md`. The charts are drawn from shapes, not chart objects, so they look the
same in PowerPoint, Keynote and Google Slides; change a number in `deck.js` and rebuild.

To rebuild (macOS, for the Menlo font of the terminal windows):

```bash
uv run python presentation/source/assets.py
npm install --no-save --prefix presentation/source pptxgenjs
node presentation/source/deck.js
```
