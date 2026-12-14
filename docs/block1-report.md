# Block 1: structured extraction

Homework 1: messy Djinni postings into JSON that matches a schema. Two models, two prompts and
two sampling settings are compared on a golden set of 30 postings. The numbers are
`results/metrics.md` (`make run`, then `python main.py eval`); the errors are
`results/mismatches.csv`.

> **The labels are Claude Code's drafts.** Claude wrote all 30 by the rules in
> `data/golden/README.md`. A person checks each one in `make label`, and none is checked yet:
> `data/golden/verified.txt` doesn't exist. Every accuracy here is agreement with Claude's
> labels. The gaps between the best configurations (0.01-0.02) are smaller than what that check
> may change.

## Setup

- **Data:** 30 Djinni Python postings from 2025-2026, picked for variety with a fixed seed:
  Ukrainian and English, 1,100 to 8,800 characters, trainee to lead, ten with a salary.
- **Schema:** `JobPosting` (`src/extraction/schemas.py`), 16 fields. The fields Djinni records
  itself use Djinni's own values. The requirements are five lists (hard skills, soft skills,
  languages, domain experience, legal conditions), each skill with a level from basic to
  expert.
- **Models:** `mistralai/mistral-small-3.2-24b-instruct` (24B) and the open-weight
  `qwen/qwen3.5-9b`, which fits a 16 GB laptop. Both run through OpenRouter with structured
  outputs.
- **Prompts:** v1, the baseline; v2, v1 plus the golden set's rules for seniority and skill
  levels (`prompts/CHANGELOG.md`).
- **Sampling:** greedy (temperature 0, top_p 1) and nucleus (temperature 0.7, top_p 0.9).
- **Repair:** an answer that fails validation gets one repair call with the errors. "1st pass"
  is valid without it; "Valid" counts the repaired ones too.

## Results

| Model | Prompt | Sampling | Valid | 1st pass | Accuracy | p50, s | p95, s | $ / 1k postings |
|---|---|---|--:|--:|--:|--:|--:|--:|
| mistral-small | v1 | greedy | 100% | 100% | 0.888 | 13.8 | 32.2 | 0.642 |
| mistral-small | v1 | nucleus | 100% | 100% | 0.885 | 14.5 | 34.9 | 0.652 |
| **mistral-small** | **v2** | **greedy** | **100%** | **97%** | **0.902** | **15.8** | **27.1** | **0.719** |
| mistral-small | v2 | nucleus | 100% | 100% | 0.895 | 16.5 | 25.3 | 0.715 |
| qwen-9b | v1 | greedy | 100% | 100% | 0.877 | 12.7 | 53.0 | 0.803 |
| qwen-9b | v1 | nucleus | 100% | 97% | 0.851 | 13.7 | 37.2 | 0.852 |
| qwen-9b | v2 | greedy | 97% | 93% | 0.852 | 15.2 | 45.1 | 0.962 |
| qwen-9b | v2 | nucleus | 93% | 87% | 0.795 | 14.0 | 83.7 | 0.948 |

The weakest fields of mistral-small v2 greedy (every field: `results/metrics.md`):

| Field | Accuracy | What it takes |
|---|--:|---|
| `hard_skills.level` | 0.49 | a level per skill, which postings rarely write |
| `seniority` | 0.53 | a level only when the posting names one |
| `soft_skills` | 0.66 | free wording mapped to a short list |
| `domain_experience` | 0.68 | the domains a candidate must know, not the company's |
| `legal` | 0.74 | conditions such as citizenship or military registration |
| `hard_skills` | 0.77 | the right ids from a list of 88 |

The fields Djinni records itself (company type, domain, employment, work formats, location,
salary currency and period) score 0.97-1.00 for mistral-small.

- **Prompt v2 helps mistral-small and, on paper, hurts qwen-9b.** mistral-small went from
  0.888 to 0.902 greedy. qwen-9b fell from 0.877 to 0.852 greedy and from 0.851 to 0.795
  nucleus, because one of OpenRouter's providers for it (Darkbloom) doesn't enforce the
  schema: it broke the schema on 6 of its 8 first answers to v2. On the postings both versions
  answered validly, v2 is ahead for qwen-9b too (0.875 to 0.901 greedy).
- **Greedy is at least as accurate as nucleus in all four pairs.** Nucleus also costs
  validity on qwen-9b (93% with v2).
- **v2 moved levels the most:** hard skills from 0.35-0.42 to 0.46-0.59, soft skills from
  0.38-0.50 to 0.66-0.74. Seniority didn't move.

## Error analysis

Five typical errors of the chosen configuration (mistral-small, v2, greedy), with the rule
each label follows (`data/golden/README.md`):

| # | Posting | Field | Expected | Got | Why |
|---|---|---|---|---|---|
| 1 | djinni-726177 | `languages[english].level` | b2 | c1 | The text says "B2 / C1 English is mandatory"; Djinni's fact line says C1. The rule takes the lowest level accepted, with this very posting as its example. The model took the fact line. |
| 2 | djinni-726177 | `salary.max_amount` | 4500 | 5000 | "$4000-4500" and "Розглядаємо до $5000". The rule reads the second as room to negotiate, not the range; the model took it for the maximum. |
| 3 | djinni-37050 | `seniority` | null | middle | No level is named. The rule says null then, even when years are asked; the model inferred one from the years. Seniority missed on 14 of 30 postings. |
| 4 | djinni-37050 | `min_experience_years` | 1 | 2 | The posting contradicts itself: "At least one year of commercial development experience" in the text, "Виключно від 2 років досвіду" in Djinni's fact line. The label takes the fewest years accepted, the model the fact line: a case for the person's check. |
| 5 | djinni-730269 | `legal` | `["citizenship"]` | `["other: Не співпрацюємо і не допускаємо …"]` | "We don't consider candidates from russia and belarus" is a condition on citizenship. The model kept the sentence as `other`. |

**The biggest class is skill levels.** `hard_skills.level` holds 184 of the run's 321
mismatches, and in 143 of them the model rates the skill higher than the label: junior as
middle 85 times, middle as senior 35 times. Postings rarely give a skill's level, so the
rules derive it: from the wording ("experience with X" is junior), then the skill's years,
then the role's level. The model reads "experience with" as working knowledge, a level up.

**One disagreement spreads.** The role's level comes from the years when no seniority is
named (0-1 junior, 2-4 middle), and a skill with no wording takes the role's level. In
error 4, 6 of the posting's 8 skill-level misses are junior read as middle, as the fact
line's 2 years would make them.

**What it means:** most misses are where the label is an inference too: levels nobody wrote,
years the posting gives twice. The fields Djinni fixes are near 1.00. The next step is the
person's check of the labels, before any more prompt work.

## Choice for production

**mistral-small, prompt v2, greedy.** It has the highest accuracy against the draft labels
(0.902), and every posting came back valid: 97% on the first pass, the rest after the repair
call. A posting takes 15.8 s at the median and 27.1 s at p95, and 1,000 postings cost $0.72.
Greedy beats nucleus in every pair and repeats itself. qwen-9b costs more per posting here
($0.80-0.96 per 1,000), is slower at p95 (37-84 s), and on v2 its validity depends on which
provider OpenRouter picks.

**What the later blocks use.** Blocks 2-4 build on the postings block 1 collected: 50 of them
are in block 2's corpus, and 450 in the job database behind block 3's MCP server. The
database reads its fields from Djinni's fact lines in code: they are fixed values, which code
reads exactly and for free. The model's extraction isn't in it. It would pay for what only
the free text holds, the skills and their levels, and those are the fields to fix first.

**The decision would change if:**
- the person's check moves the labels: the four mistral-small configurations are within
  0.017 of each other, less than that check may change;
- the postings must not leave our machines: qwen-9b with v1, greedy (0.877, all valid) runs
  on a 16 GB laptop through Ollama (`qwen-local`);
- someone waits for the answer: 15.8 s suits a batch job, not a form;
- the volume grows a lot: at $0.72 per 1,000 postings a million cost $720, so cost alone
  wouldn't change the choice.
