# Benchmark before: 72 requests, 24 questions, 2026-12-01

| | p50, s | p99, s |
|---|--:|--:|
| End to end | 5.587 | 55.137 |
| TTFT (the answer's first token) | 5.144 | 54.732 |
| First event (TTFB) | 0.006 | 0.016 |
| Cold: the first request after start-up (2.84 s to start) | 4.979 (TTFT 4.39) | |

| Stage | mean, s | p50, s | p99, s |
|---|--:|--:|--:|
| model | 4.35 | 2.488 | 22.159 |
| tools | 5.766 | 3.295 | 32.952 |
| embed | 1.037 | 0.631 | 4.022 |
| search | 0.013 | 0.009 | 0.062 |
| rerank | 4.698 | 1.935 | 25.478 |
| guard | 0.0 | 0.0 | 0.001 |

Tokens a request: {'input': 11538, 'output': 260}. Per 1,000 requests: {'model': 0.5197, 'query_embeddings': 0.00021, 'rerank_cpu_s': 4698.3, 'judge': 0.0, 'total': 0.52}.
Statuses: {'answered': 69, 'stopped': 3}.
