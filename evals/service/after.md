# Benchmark after: 72 requests, 24 questions, 2026-12-01

| | p50, s | p99, s |
|---|--:|--:|
| End to end | 4.518 | 27.138 |
| TTFT (the answer's first token) | 4.096 | 27.079 |
| First event (TTFB) | 0.007 | 0.01 |
| Cold: the first request after start-up (2.25 s to start) | 6.281 (TTFT 5.45) | |

| Stage | mean, s | p50, s | p99, s |
|---|--:|--:|--:|
| model | 4.102 | 2.618 | 14.003 |
| tools | 2.91 | 2.003 | 12.272 |
| embed | 0.816 | 0.548 | 2.631 |
| search | 0.013 | 0.013 | 0.044 |
| rerank | 2.064 | 0.93 | 10.722 |
| guard | 0.0 | 0.0 | 0.001 |

Tokens a request: {'input': 11362, 'output': 252}. Per 1,000 requests: {'model': 0.5311, 'query_embeddings': 0.00022, 'rerank_cpu_s': 2064.1, 'judge': 0.0, 'total': 0.5314}.
Statuses: {'answered': 71, 'stopped': 1}.
