"""The service's latency and cost benchmark (homework 4): `make bench`.

Through the real app, in process: its lifespan (the models' client, the index, the MCP
server), the API (SSE, /v1/ask/stream, with the cache bypassed), real models; Redis in
process. QUESTIONS (evals/service/questions.txt) are 24 different ones (postings, laws, the
job database, no tool needed,
no answer), asked one at a time in `passes` passes. The first request after start-up is the
cold one and is reported apart.

For every request: the time to the first event (TTFB), to the answer's first token (TTFT) and
to the end; and from its trace, the time in each stage: the model's calls, each tool, and
inside a corpus search its query embedding, BM25 and vector search, and rerank; the input
guardrails. Cost: what OpenRouter billed (the usage's `cost` field) for the model and the
query embeddings, per 1,000 requests; the cross-encoder runs on the CPU, so its cost is its
seconds, not dollars.
"""

import asyncio
import json
import os
import secrets
import statistics
import time
from datetime import date
from pathlib import Path
from typing import Any

import httpx

from extraction.collect import write_file
from service.settings import ROOT

OUT = ROOT / "evals" / "service"
QUESTIONS = (OUT / "questions.txt").read_text("utf-8").splitlines()


async def run_bench(passes: int = 3, out: Path = OUT, label: str = "bench") -> dict[str, Any]:
    """The app under uvicorn on a local port, so the stream reaches the client as it is sent
    (httpx's in-process ASGI transport buffers a response, which would hide TTFT)."""
    import socket

    import uvicorn

    from service.app import create_app

    os.environ.setdefault("REDIS_URL", "memory://")
    key = secrets.token_urlsafe(24)
    os.environ["SERVICE_API_KEYS"] = f"{key}:bench"
    app = create_app()
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    started = time.perf_counter()
    serving = asyncio.create_task(server.serve())
    while not server.started:
        if serving.done():
            serving.result()  # start-up failed: raise its error
        await asyncio.sleep(0.05)
    startup_s = time.perf_counter() - started
    svc = app.state.services
    svc.settings.rate_limit.requests = 1_000_000  # the benchmark measures, it doesn't throttle
    svc.settings.budget.usd, svc.settings.budget.tokens = 1_000.0, 10**9
    embedder = svc.embedder
    before = dict(embedder.usage) if embedder else {}
    rows: list[dict[str, Any]] = []
    try:
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", timeout=300) as http:
            for run in range(1, passes + 1):
                for i, question in enumerate(QUESTIONS):
                    row = await _one(http, key, question, svc.traces)
                    rows.append(row | {"pass": run, "cold": run == 1 and i == 0})
                    print(
                        f"{label} pass {run} q{i + 1:02d} {row['e2e_s']:6.2f}s "
                        f"ttft {row['ttft_s']} {row['status']}",
                        flush=True,
                    )
        embeddings = (
            {k: embedder.usage[k] - before.get(k, 0) for k in embedder.usage} if embedder else {}
        )
    finally:
        server.should_exit = True
        await serving
    report = summarize(rows, embeddings, startup_s)
    report["label"] = label
    write_file(
        out / f"{label}.json",
        json.dumps({"report": report, "rows": rows}, ensure_ascii=False, indent=1) + "\n",
    )
    write_file(out / f"{label}.md", markdown(report))
    return report


async def _one(http: httpx.AsyncClient, key: str, question: str, traces: Path) -> dict[str, Any]:
    t0 = time.perf_counter()
    ttfb = ttft = None
    done: dict[str, Any] = {}
    event = None
    headers = {"X-API-Key": key, "Cache-Control": "no-cache"}
    async with http.stream(
        "POST", "/v1/ask/stream", json={"question": question}, headers=headers
    ) as response:
        async for line in response.aiter_lines():
            if line.startswith("event:"):
                event = line[6:].strip()
                ttfb = ttfb if ttfb is not None else time.perf_counter() - t0
            elif line.startswith("data:"):
                if event == "token" and ttft is None:
                    ttft = time.perf_counter() - t0
                if event in ("done", "error"):
                    done = json.loads(line[5:]) | {"event": event}
    e2e = time.perf_counter() - t0
    trace = _trace(traces, done.get("trace_id")) if done.get("trace_id") else None
    return {
        "question": question,
        "status": done.get("status", done.get("event", "error")),
        "ttfb_s": round(ttfb or e2e, 3),
        "ttft_s": round(ttft, 3) if ttft is not None else None,
        "e2e_s": round(e2e, 3),
        "steps": done.get("usage", {}).get("steps"),
        "tools": trace and [e["name"] for e in trace["events"] if e["type"] == "tool_call"],
        "input_tokens": done.get("usage", {}).get("input_tokens", 0),
        "output_tokens": done.get("usage", {}).get("output_tokens", 0),
        "cost_usd": done.get("usage", {}).get("cost_usd", 0.0),
        "stages": stages(trace) if trace else {},
    }


def _trace(folder: Path, trace_id: str) -> dict[str, Any] | None:
    for path in sorted(folder.glob("*.jsonl"), reverse=True):
        for line in reversed(path.read_text("utf-8").splitlines()):
            if f'"trace_id": "{trace_id}"' in line:
                return json.loads(line)
    return None


def stages(trace: dict[str, Any]) -> dict[str, float]:
    """Seconds per stage. Tools that run together overlap; `tools` is their wall time."""
    out = {"model": 0.0, "tools": 0.0, "embed": 0.0, "search": 0.0, "rerank": 0.0, "guard": 0.0}
    tool_ms: dict[int, float] = {}
    for event in trace["events"]:
        if event["type"] == "llm":
            out["model"] += event["ms"] / 1000
        elif event["type"] == "tool" and "ms" in event:
            step = sum(
                1 for e in trace["events"][: trace["events"].index(event)] if e["type"] == "llm"
            )
            tool_ms[step] = max(tool_ms.get(step, 0), event["ms"])
            for stage, ms in (event.get("stages") or {}).items():
                out[stage.removesuffix("_ms")] = out.get(stage.removesuffix("_ms"), 0) + ms / 1000
        elif event["type"] == "guard" and event.get("stage"):
            out["guard"] += event.get("ms", 0) / 1000
    out["tools"] = sum(tool_ms.values()) / 1000
    return {k: round(v, 3) for k, v in out.items()}


def _pct(values: list[float], q: float) -> float | None:
    values = sorted(v for v in values if v is not None)
    if not values:
        return None
    return round(values[min(len(values) - 1, max(0, round(q * (len(values) - 1))))], 3)


def summarize(rows: list[dict], embeddings: dict, startup_s: float) -> dict[str, Any]:
    warm = [r for r in rows if not r["cold"]]
    cold = next(r for r in rows if r["cold"])
    stage_names = ["model", "tools", "embed", "search", "rerank", "guard"]
    by_stage = {
        name: {
            "p50": _pct([r["stages"].get(name, 0) for r in warm], 0.5),
            "p99": _pct([r["stages"].get(name, 0) for r in warm], 0.99),
            "mean": round(statistics.mean(r["stages"].get(name, 0) for r in warm), 3),
        }
        for name in stage_names
    }
    model_cost = statistics.mean(r["cost_usd"] for r in warm)
    embed_cost = embeddings.get("cost_usd", 0) / max(1, len(rows))
    rerank_s = statistics.mean(r["stages"].get("rerank", 0) for r in warm)
    return {
        "date": date.today().isoformat(),
        "requests": len(rows),
        "distinct_questions": len({r["question"] for r in rows}),
        "startup_s": round(startup_s, 2),
        "cold": {k: cold[k] for k in ("question", "ttfb_s", "ttft_s", "e2e_s", "stages")},
        "e2e_s": {
            "p50": _pct([r["e2e_s"] for r in warm], 0.5),
            "p99": _pct([r["e2e_s"] for r in warm], 0.99),
            "mean": round(statistics.mean(r["e2e_s"] for r in warm), 3),
        },
        "ttft_s": {
            "p50": _pct([r["ttft_s"] for r in warm], 0.5),
            "p99": _pct([r["ttft_s"] for r in warm], 0.99),
        },
        "ttfb_s": {
            "p50": _pct([r["ttfb_s"] for r in warm], 0.5),
            "p99": _pct([r["ttfb_s"] for r in warm], 0.99),
        },
        "stages_s": by_stage,
        "tokens_per_request": {
            "input": round(statistics.mean(r["input_tokens"] for r in warm)),
            "output": round(statistics.mean(r["output_tokens"] for r in warm)),
        },
        "cost_per_1k_usd": {
            "model": round(1000 * model_cost, 4),
            "query_embeddings": round(1000 * embed_cost, 5),
            "rerank_cpu_s": round(1000 * rerank_s, 1),
            "judge": 0.0,
            "total": round(1000 * (model_cost + embed_cost), 4),
        },
        "statuses": {s: sum(r["status"] == s for r in rows) for s in {r["status"] for r in rows}},
    }


def markdown(report: dict[str, Any]) -> str:
    e2e, ttft, ttfb, cold = report["e2e_s"], report["ttft_s"], report["ttfb_s"], report["cold"]
    lines = [
        f"# Benchmark {report['label']}: {report['requests']} requests, "
        f"{report['distinct_questions']} questions, {report['date']}",
        "",
        "| | p50, s | p99, s |",
        "|---|--:|--:|",
        f"| End to end | {e2e['p50']} | {e2e['p99']} |",
        f"| TTFT (the answer's first token) | {ttft['p50']} | {ttft['p99']} |",
        f"| First event (TTFB) | {ttfb['p50']} | {ttfb['p99']} |",
        f"| Cold: the first request after start-up ({report['startup_s']} s to start) "
        f"| {cold['e2e_s']} (TTFT {cold['ttft_s']}) | |",
        "",
        "| Stage | mean, s | p50, s | p99, s |",
        "|---|--:|--:|--:|",
        *(
            f"| {name} | {s['mean']} | {s['p50']} | {s['p99']} |"
            for name, s in report["stages_s"].items()
        ),
        "",
        f"Tokens a request: {report['tokens_per_request']}. "
        f"Per 1,000 requests: {report['cost_per_1k_usd']}.",
        f"Statuses: {report['statuses']}.",
    ]
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    import argparse

    from dotenv import load_dotenv

    load_dotenv()
    parser = argparse.ArgumentParser(prog="python main.py service bench")
    parser.add_argument("--passes", type=int, default=3)
    parser.add_argument("--label", default="bench")
    args = parser.parse_args(argv)
    report = asyncio.run(run_bench(args.passes, label=args.label))
    print(markdown(report))
    return 0


async def alert_demo(out: Path = OUT) -> list[dict[str, Any]]:
    """The failover alert, live: the first model fails (FAULTS=503 on it), the fallback
    answers, and after five calls ModelFailover fires. The service's log and /v1/alerts are
    written to evals/service/alert-demo.log."""
    import io
    import logging

    import uvicorn

    from service.app import create_app

    os.environ["FAULTS"] = "503:model:openai/gpt-6-luna"
    os.environ.setdefault("REDIS_URL", "memory://")
    key = secrets.token_urlsafe(24)
    os.environ["SERVICE_API_KEYS"] = f"{key}:demo"
    captured = io.StringIO()
    app = create_app()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8799, log_level="warning"))
    serving = asyncio.create_task(server.serve())
    while not server.started:
        if serving.done():
            serving.result()
        await asyncio.sleep(0.05)
    handler = logging.StreamHandler(captured)
    logging.getLogger("service").addHandler(handler)
    handler.setFormatter(logging.getLogger("service").handlers[0].formatter)
    questions = ["Привіт!", "Що ти вмієш?", "Hello, what can you do?", "Добрий день!",
                 "Як англійською «вакансія»?", "Скільки буде 12 × 3500?"]  # fmt: skip
    try:
        async with httpx.AsyncClient(base_url="http://127.0.0.1:8799", timeout=120) as http:
            for question in questions:
                r = await http.post(
                    "/v1/ask", json={"question": question}, headers={"X-API-Key": key}
                )
                print(r.status_code, r.json().get("status"), flush=True)
            alerts = (await http.get("/v1/alerts", headers={"X-API-Key": key})).json()
            metrics = (await http.get("/metrics")).text
    finally:
        server.should_exit = True
        await serving
        del os.environ["FAULTS"]
    lines = [
        line
        for line in metrics.splitlines()
        if line.startswith(
            ("agent_model_calls", "agent_model_failovers", "agent_alerts_firing", "agent_errors")
        )
        and "_created" not in line
    ]
    write_file(
        out / "alert-demo.log",
        captured.getvalue()
        + "\nGET /v1/alerts\n"
        + json.dumps(alerts, ensure_ascii=False, indent=1)
        + "\n\nGET /metrics (excerpt)\n"
        + "\n".join(lines)
        + "\n",
    )
    return alerts
