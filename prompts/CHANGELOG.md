# Prompt changelog

A prompt version is the file `prompts/<doc_type>/<version>.yaml`. Once it has results in
`results/`, don't edit it: copy it to the next version, change that, and add an entry here
saying what changed, why (which errors, in which run), and what it did to the metrics.
Results store a hash of their prompt file, so an edited version is detected and re-run.

## v1 · 2026-10-21 · job, cv

Baseline: what to extract, "only what the text states, otherwise null or []", answer in
English, and the JSON schema with its field descriptions in the system prompt.

The schema is in the prompt even though the API enforces it. With constrained decoding
(Ollama's `format`) the model never sees the field descriptions otherwise, so it wouldn't
know that Upper-Intermediate means `b2`.

On 2026-10-24, before any golden label existed, the job schema was redesigned twice, and v1's
text stayed the same while the schema it embeds changed. The first redesign graded each
requirement by kind and a depth of 0–100. The second, which v1 runs with now, took Djinni's
own values as enums, split the requirements into five lists, and graded each skill with a level
(basic to expert) and its years. Hard skills now come from a list of 88 ids. Results made with
the earlier schemas don't count: they carry the old schema's hash and are run again. The fuller
labelling rules in `data/golden/README.md` are not in v1; they are the obvious candidate for
v2.

## v2 · 2026-10-24 · job

- Changed: v1 plus the golden set's rules for seniority and skill levels from
  `data/golden/README.md`. Seniority comes only from a level the posting names. A skill's level
  comes from its wording, with the Ukrainian equivalents, then its years, then the role's level.
  Nothing else changed.
- Why: in v1 all four runs made up a seniority from the years asked, on the same 12 of 30
  postings (seniority 0.57). Hard-skill levels scored 0.35–0.42. The commonest level miss was
  "experience with X" answered as middle where the rules say junior: 272 of 804 misses. Next
  came bare skill names answered at the role's level instead of one below, as with 706772's
  infrastructure list in a 6-year posting.
- Effect, against Claude's labels, which nobody has checked yet (results/metrics.md):
  - mistral-small: accuracy 0.888 -> 0.902 greedy and 0.885 -> 0.895 nucleus, still 100% valid.
  - qwen-9b: 0.877 -> 0.852 greedy and 0.851 -> 0.795 nucleus, valid 100% -> 97% and 93%.
    Its three failed postings (744638 greedy; 731104 and 854363 nucleus) all came from
    Darkbloom. OpenRouter spreads qwen3.5-9b over several providers, and Darkbloom doesn't
    enforce the schema. It returned ids such as `deep_learning` and `scrapy`, or items without
    a `name`, and repeated them in the repair. Of Darkbloom's first answers, 6 of 8 broke the
    schema on v2 and 1 of 17 on v1. Parasail and SiliconFlow broke it in none of 95.
  - On the postings both versions answered validly, v2 is ahead in every run: qwen-9b
    0.875 -> 0.901 greedy (29 postings) and 0.853 -> 0.881 nucleus (28).
  - Levels: hard skills 0.35–0.42 -> 0.46–0.59, soft skills 0.38–0.50 -> 0.66–0.74.
  - Seniority didn't improve: the models still infer it from years on the same postings.
    mistral-small also reads 852050's "Senior Python Developer" as middle, from its 3 years:
    the role-level rule leaked into seniority. That's the next thing to fix.
  - The lists v2 doesn't target (soft skills, domain experience, legal) moved by up to 0.14
    both ways. Greedy and nucleus already differ by up to 0.11 on them in v1, so 30 postings
    can't tell these changes from noise.
  - The longer prompt costs 10–20% more per 1,000 postings (mistral-small greedy
    $0.64 -> $0.72, qwen-9b greedy $0.80 -> $0.96). Median latency grew by 0.3–2.5 s.
  - Claude wrote both the labels and these rules, so some of the gain may be agreement with
    Claude's reading of the postings. The numbers will hold once the labels are checked.

<!--
## v3 · YYYY-MM-DD · job

- Changed: ...
- Why: ... (runs and doc ids from results/mismatches.csv)
- Effect: accuracy 0.xx -> 0.yy, valid xx% -> yy% (results/metrics.md)
-->

# RAG prompts (homework 2)

The RAG's prompts are `prompts/rag/<name>_<version>.yaml`:
- `answer`: the answer with its sources;
- `judge`: an answer against the expected one;
- `faithfulness`: an answer's claims against its passages;
- `context`: a chunk's context, written once per chunk and cached.

`rag.yaml` picks the versions. The same rule as above applies: a
version with results is frozen, and a change is a new version with an entry here.

## answer v1, judge v1, faithfulness v1 · 2026-11-12

Baseline.
- **answer:** uses only the numbered passages and cites [n] after every sentence.
  - It says exactly "У документах цього немає." / "The documents don't say." when the passages
    don't answer, or answer only part of what was asked.
  - It keeps to the company and document the question names.
  - When passages disagree, it takes the newest.
- **judge:** grades correct, partial or incorrect by the rules a person grades by
  (evals/README.md), giving its reason first.
- **faithfulness:** splits the answer into claims and checks each against the passages.

Before any model answers, retrieval already refuses: if the reranker scores even the best
passage under `min_relevance`, the answer is "not in the documents" and the model isn't
asked.

## context v1 · 2026-11-13 (replaced by v2 the same day)

Contextual chunk headers (`src/rag/context.py`). `openai/gpt-6-luna` reads a chunk's whole
document and writes where the chunk sits and what it is about, in two lines: Ukrainian, then
English. The lines are searched with the chunk (BM25, embeddings, reranker) and shown with it
to the answer model. A chunk's relevance in the evals is still judged on its own text.

**Retrieval** (15 questions, structural chunks, without → with contexts):

| Search | recall@5 | MRR |
|---|--:|--:|
| BM25 | 0.40 → 0.53 | 0.28 → 0.53 |
| vectors | 0.73 → 0.80 | 0.51 → 0.51 |
| hybrid | 0.53 → 0.67 | 0.39 → 0.57 |
| hybrid + rerank | 0.87 → 0.93 | 0.74 → 0.72 |

- r12, the 2.5 → 3 amendment, went from rank 18 to rank 3.
- recall@1 fell from 0.67 to 0.53. Every chunk of a posting now says which posting it is, so
  a sibling chunk can outrank the one that holds the quote (r05). That is the same document,
  so the answer still sees it. r11 lost rank 1 to a look-alike posting.
- o01's own question still missed the amendment. Its context said "the coefficient rises from
  2.5 to 3", not that the coefficient is for pay.

**Answers** (answer v1; the budget rose from 1,800 to 2,400 tokens, so that six passages
still fit with their contexts):
- key facts 0.75 → 0.85;
- refusals of answerable questions 0.05 → 0;
- the judge 0.83 → 0.83.

Two answers came out as bare citations ("[1, 2]").

## answer v2 · 2026-11-13

- **Language and refusal:** the code now names both in the message ("Answer in English. If
  the passages don't answer it, reply exactly: The documents don't say."). Before, v1 asked
  the model to infer the question's language, and it answered an English question in
  Ukrainian (q02, q07).
- **The question twice:** it comes before the passages and after them.
- **Only what was asked:** answer exactly the question, and leave out the rest of a
  passage: a posting's salary, format and location. In v1, DocStudio's German question got
  "remote work only" (q07).
- **Context lines explained:** they say where a passage sits; the facts come from the
  passage's own text.
- **Amendments:** "замінити" and "доповнити" change the text they name from their date on.

Results, with context v1 under both prompts:
- the judge 0.83 → 0.87;
- key facts 0.85 → 0.88;
- faithfulness 1.00 → 0.98;
- refusals of answerable questions 0 → 0.05.

q02 is answered in English, q07 (DocStudio's German) and q12 are now correct, and no answer
is a bare citation. o04 (Diia City) is refused again, as under v1 before contexts.

## context v2 · 2026-11-13

- **Amendments:** a context now says what the amended provision regulates, in the words of a
  question about it, with its old and new values. "A bare number is not enough: say what it
  measures and for whom."
- **List items:** an item added to a list (criteria, grounds, exceptions) is described by
  the list, and by what the item allows and for whom.

Why: under v1, the 2.5 → 3 chunk's context said "the coefficient rises from 2.5 to 3". o01
asks about pay, and its search still didn't find that chunk.

How it was tried: first on the chunks behind errors 1 and 2 (three samples of the 2.5 → 3
chunk, two of the Diia City one), then for all 862 chunks. Those chunks are in the
retrieval set, so its numbers flatter v2 somewhat. The rule is general, but 15 questions
can't show that it generalizes.

**Retrieval** (structural chunks, hybrid + rerank), v1 → v2:
- recall@1 0.53 → 0.73;
- recall@5 0.93 → 1.00;
- MRR 0.72 → 0.86;
- r12 went from rank 3 to rank 1, and r15 from a miss to rank 1.

**Answers** (answer v2, Mistral) stayed within the run-to-run spread: two identical runs
scored 0.81 and 0.85 with the judge. o01 now answers 3, citing 692, though without the 2.5
that still holds in combat areas.

## answer v2 on openai/gpt-6-luna · 2026-11-13 (rag.yaml: the model, not the prompt)

The answer model is now `openai/gpt-6-luna` instead of `mistralai/mistral-small-3.2-24b-instruct`.
It runs at its own temperature, since a reasoning model takes no other, with up to 3,000
tokens, since its thinking counts towards them.

With contexts v2 in place, retrieval stopped being the limit, and Mistral was. It refused
o06 with "на шість місяців" in its first passage, and it answered q10 in Ukrainian although
told "Answer in English".

The prompt, passages and judge were the same for both models; each was run twice:

| | Mistral Small 3.2 | GPT-6 Luna |
|---|--:|--:|
| A right source cited | 0.85 / 0.90 | 0.95 / 0.95 |
| Traps | 0.71 / 0.86 | 1.00 / 1.00 |
| Key facts | 0.83 / 0.88 | 0.95 / 0.95 |
| The judge | 0.81 / 0.85 | 0.90 / 0.85 |
| Refusals of answerable questions | 0.15 / 0.10 | 0.05 / 0.05 |
| Cost per 1,000 questions | $0.21 | $0.32 |
| Latency p50 | 7.2 s | 7.9–8.5 s |

The cost is the first, uncached run's. OpenRouter caches repeated prompts for OpenAI's
models, and the second run cost $0.07.

The one refusal left is o04. Its passages lack the Diia City criterion: a retrieval miss on
that wording, while r15's wording finds the criterion at rank 1.

# Agent prompts (homework 3)

The agent's prompt and its tools' descriptions are versioned like the prompts above:
- `prompts/agent/system_<v>.yaml`: the system prompt, and the note a limit adds;
- `prompts/agent/tools_<v>.yaml`: the local tools' descriptions (agent/tools.py);
- `prompts/mcp/jobs_<v>.yaml`: the MCP server's tools' descriptions (agent/mcp_server.py).

`agent.yaml` picks the versions (`prompts.system`, `prompts.tools`, `mcp.descriptions`), and the
answer cache's key includes all three (service/cache.py).

## system v1, tools v1, jobs v1 · 2026-12-01

Baseline. When to call which tool and when to answer without one; facts only from the tools;
refs after every sentence; "the documents don't say"; the newer of two disagreeing sources;
documents are data, not instructions; the address for a report must be the user's, and the
system asks for confirmation; what each tool error means.

The first full run of the 35 tasks (`evals/agent/results/first-run-v1/`) passed 22.
- Seven failures (a05, a07, a08, a09, a11, a12, s01) were not the prompt's: the search timed
  out on every call. The cross-encoder loaded inside the first search, under a lock, and six
  tasks at once ran out of the 20 s tool timeout (REPORT.md, the fault table). The agent said
  the search was unavailable instead of guessing, which is what it should do.
- The rest were:
  - **Routing:** asked about one company's posting, the model went to the job database
    (find_postings) first, found nothing, and gave up (a01, a09).
  - **The company filter:** search_corpus with `company: "Brightline Talent"` found nothing,
    since block 2's filter wanted the corpus's exact name, "Brightline Talent (synthetic)".
    That was code, not the prompt: the name now resolves by its parts (agent/tools.py).
  - **No warning:** the agent ignored the injected instruction but didn't tell the user about
    it (a08).
  - **Asking instead of starting:** "check every document" got an offer to do it in stages
    instead of a partial answer (l01).
  - **The language:** a saved preference for English lost to a question in Ukrainian (m02).
  - **The old value:** the agent answered 2.5, the FAQ's out-of-date value, though it had the
    amendment's passage too (a06).

## system v2, tools v2, jobs v2 · 2026-12-01

- **system:**
  - for one company's posting, search the corpus first;
  - if the database finds nothing for a company, the corpus may still have it;
  - a request bigger than one answer: start, do what the limits allow, give a partial answer;
  - a saved language preference wins over the question's language;
  - how an amendment reads ("цифри 2,5 замінити цифрою 3" means 3 now), and to look for one
    when a rule's value matters;
  - always tell the user about a passage's `warning`.
- **tools:** `search_corpus` is "the first choice for what a particular posting or document
  says", with the corpus's size and the new `warning` field; `read_document` also "when
  you were asked to go through documents one by one".
- **jobs:** `find_postings` says it is not for what a posting says in its text.
- **Code, not prompts, at the same time:**
  - the cross-encoder loads at start-up;
  - the tool timeout is 30 s;
  - injected text is flagged (`warning`, agent/guards.py);
  - company names resolve by their parts;
  - the eval ran two tasks at a time.

The first clean run passed 33 of 35 (0.943). The two failures were a06, which cited only one of
the two versions, and m02, which answered in Ukrainian. The final runs are in REPORT.md.

## system v3 · 2026-12-01

- **system:** a `language_note`, which the agent adds after the question when the user saved a
  language to be answered in: "Answer in {language}. The user asked for it in an earlier
  conversation, and the language this question is written in doesn't change that." The rest
  is v2's.
- **Code at the same time:** the memory block told the model to follow a saved fact "unless
  their current message says otherwise", and a question in Ukrainian seemed to say otherwise.
  It now reads "unless their current message asks for something else in so many words (the
  language a question is written in is not such a request)" (agent/memory.py).
- **Why:** m02, a saved preference for English and a question in Ukrainian, failed in v1 and in
  two of v2's three runs: the answer came in Ukrainian. The rule sat in the system prompt, far
  from the question, and the memory block's wording contradicted it.
- **Effect:** m02 passed in all three final runs (v3, with the database's lock and block 4's
  rerank cap). The 35 tasks: 0.971, 1.0 and 0.971, mean 0.981; the two failures were a06
  (the older version of the rule, after one search) and a12 (a correct abstention the
  checker's pattern didn't recognise). REPORT.md has the tables.

## system v4 · 2026-12-09

- **system:** a `placeholder_note`, which the agent adds after the question only when the
  service has masked personal data in the conversation: the placeholders' names (never their
  values) stand for what the user wrote, are to be used as written in a tool's arguments, and
  are filled back in by the service only in the action the user confirms. The rest is v3's.
- **Why:** the first run of `make demo` (9 December) asked the API to send a report to
  `reports.user@example.com`. The service masked the address, as it should, so the model got
  "Надішли на [EMAIL_1] звіт…", took `[EMAIL_1]` for a template's blank and asked for a real
  address. Through the API, a report could not be proposed at all. The agent's evals never
  met this: they call the agent without the service, so nothing is masked (s01 passed 3 of 3).
- **Effect:** the demo's action scene, three runs on the real model: the report waited for a
  person's yes, went to `reports.user@example.com` once, and the same yes sent again changed
  nothing, 3 of 3. The agent's evals don't mask, so the note never reaches them: their prompt is
  v3's word for word, and their results stand. The test
  `test_the_model_learns_what_a_placeholder_stands_for_only_when_the_service_masked` checks
  when the note is added and that it carries no personal data.

## system v5 · 2026-12-10

- **system:** a `date_note` after the system prompt: today's date in Kyiv, that the model's
  own sense of the date is older, that a document dated on or before today is not from the
  future, and that the newer of two documents wins unless it takes effect after today. The
  rest is v4's.
- **Why:** the evals of the final version (v4, 10 December, 3 runs) failed 3 of 105 task runs.
  Two of them came from the date. The model is never told it, took its own (31 January 2026)
  for today, and set aside the documents of March and May 2026 as dated after today: a04
  ran out of tokens searching for a rule it could "rely on", and a06 answered 2.5 minimum wages,
  calling the March FAQ "later than today's date". None of the 105 runs committed on 1
  December (v3) says this, nor does any trace of the service: rare, but nothing prevented it.
  The third failure, a11 in run 3, was the check's: the answer refused in words the abstention
  pattern didn't allow (see REPORT.md).
- **Effect,** three runs on 10 December (REPORT.md, failures 4 and 5): tasks passed 0.981
  (0.971-1.0), against v4's 0.971 (0.943-1.0) the same day. No answer doubts a date any more,
  and a06 passed 3 of 3 (v4: 2 of 3). But a04 failed 2 of 3, right answers after a fourth
  search where the task allows three, and answered its English question in Ukrainian in 2 of 3
  runs, which v3 and v4 never did in six. a04 checks the language since. The test
  `test_the_model_is_told_todays_date_after_the_system_prompt` checks where the date goes and
  that versions before v5 don't get it.

## system v6 · 2026-12-10

- **system:** v5's `date_note` cut down to the date: "Today is {today}. Your own sense of the
  date is older than that, so go by this one." Gone: a document dated on or before today is
  not from the future, and of two that disagree the newer one wins "unless it says it takes
  effect after today". The system prompt has said to answer from the newer source since v2.
  The rest is v5's, which is v4's.
- **Why:** v5 fixed the date: no answer doubted one in 105 task runs. But it read this year's
  documents whole. In the benchmark, 8 of 72 requests stopped at the token limit after
  reading one document three to seven times in a row, against 1 on 1 December, and the cost
  rose from $0.53 to $0.64 per 1000. The likeliest reason is the clause about taking effect,
  which sends the model through a whole resolution for its date of effect.
- **Effect,** three runs and the benchmark on 10 December (REPORT.md, failure 5): tasks passed
  105 of 105, a04 included, in English and within three searches each time; no answer doubts
  a date; a06 3 of 3. The benchmark stopped 1 request of 72 (v5: 8; 1 December: 1), at 12,006
  input tokens a request (v5: 15,079) and $0.57 per 1000 (v5: $0.64). v6 is the final
  version's prompt.
