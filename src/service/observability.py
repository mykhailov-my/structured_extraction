"""Traces, metrics, logs and alerts.

Traces: the agent's (agent/trace.py), one a request, with every stage (the model, each tool and
inside the search its embedding, search and rerank, the guardrails and the cache), tokens and
dollars, PII-redacted, in data/agent/traces/<date>.jsonl; the response's X-Trace-Id names it.

Metrics, /metrics in Prometheus' format, the four golden signals:
- latency: agent_request_seconds, agent_ttft_seconds, agent_stage_seconds{stage};
- traffic: agent_requests_total, agent_tokens_total, agent_cost_usd_total;
- errors: agent_errors_total{kind} (provider_error, provider_429, model_unavailable,
  tool_unavailable, http_5xx), agent_guardrail_blocks_total{rule}, and "don't know" in
  agent_answers_total{outcome};
- saturation: agent_inflight_requests, agent_jobs{status}, agent_rate_limit_used_share{user},
  agent_budget_used_share{user}.

Logs: one JSON line a request (logger "service"), through the same PII redaction.

Alerts, checked after every request over the last `window_s` (README.md, "Alerts"):
- ModelFailover: at least `failover_min_calls` model calls and `failover_share` of them were
  answered by the fallback (failed over, or sent there by the circuit breaker);
- BudgetBurn: a key used `budget_share` of its daily budget;
- DontKnowSpike: at least `dont_know_min` answers and `dont_know_share` of them "don't know".
A firing alert is logged as a WARNING JSON line, shown at /v1/alerts and in agent_alerts_firing,
and POSTed to ALERT_WEBHOOK_URL when it is set.
"""

import asyncio
import json
import logging
import time
from collections import deque
from typing import Any

import httpx
from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram

from agent.trace import Trace
from service.pii import redact
from service.settings import Alerts as AlertConfig

log = logging.getLogger("service")
_SECONDS = (0.05, 0.1, 0.25, 0.5, 1, 2, 4, 8, 15, 30, 60, 120)


class Metrics:
    def __init__(self) -> None:
        r = self.registry = CollectorRegistry()
        self.requests = Counter(
            "agent_requests_total", "Requests", ["endpoint", "status"], registry=r
        )
        self.latency = Histogram(
            "agent_request_seconds", "End to end", ["endpoint"], buckets=_SECONDS, registry=r
        )
        self.ttft = Histogram(
            "agent_ttft_seconds", "To the answer's first token", buckets=_SECONDS, registry=r
        )
        self.stage = Histogram(
            "agent_stage_seconds",
            "A stage, from the trace",
            ["stage"],
            buckets=_SECONDS,
            registry=r,
        )
        self.errors = Counter("agent_errors_total", "Errors", ["kind"], registry=r)
        self.answers = Counter("agent_answers_total", "Answers by outcome", ["outcome"], registry=r)
        self.guard = Counter(
            "agent_guardrail_blocks_total", "Blocked or flagged", ["rule"], registry=r
        )
        self.tokens = Counter("agent_tokens_total", "Model tokens", ["direction"], registry=r)
        self.cost = Counter("agent_cost_usd_total", "Model dollars", registry=r)
        self.cache = Counter("agent_cache_total", "Cache lookups", ["result"], registry=r)
        self.model_calls = Counter(
            "agent_model_calls_total",
            "Calls to a model, by the model that answered",
            ["model"],
            registry=r,
        )
        self.failovers = Counter(
            "agent_model_failovers_total", "Calls that failed over", registry=r
        )
        self.inflight = Gauge("agent_inflight_requests", "Requests in progress", registry=r)
        self.jobs = Gauge("agent_jobs", "Background jobs", ["status"], registry=r)
        self.budget_used = Gauge(
            "agent_budget_used_share", "Daily budget used", ["user"], registry=r
        )
        self.rate_used = Gauge(
            "agent_rate_limit_used_share", "Request window used", ["user"], registry=r
        )
        self.alerts = Gauge("agent_alerts_firing", "Alerts firing", ["alert"], registry=r)

    def observe(self, trace: Trace, outcome: str) -> None:
        """A finished request's trace, as stage timings, tokens, dollars and errors."""
        self.answers.labels(outcome).inc()
        self.tokens.labels("input").inc(trace.input_tokens)
        self.tokens.labels("output").inc(trace.output_tokens)
        self.cost.inc(trace.cost_usd)
        for event in trace.events:
            kind = event["type"]
            if kind == "llm":
                self.model_calls.labels(event.get("model") or "unknown").inc()
                self.stage.labels("model").observe(event["ms"] / 1000)
                for failure in event.get("fallback_from") or []:
                    self.failovers.inc()
                    self.errors.labels(
                        "provider_429" if "RateLimit" in failure else "provider_error"
                    ).inc()
            elif kind == "llm_error":
                self.errors.labels("model_unavailable").inc()
            elif kind == "tool":
                if event.get("status") == "unavailable":
                    self.errors.labels("tool_unavailable").inc()
                if "ms" in event:
                    self.stage.labels(f"tool:{event['name']}").observe(event["ms"] / 1000)
                for stage, ms in (event.get("stages") or {}).items():
                    self.stage.labels(stage.removesuffix("_ms")).observe(ms / 1000)
            elif kind == "guard":
                self.guard.labels(event["rule"]).inc()
                if "ms" in event and event.get("stage"):
                    self.stage.labels("guard").observe(event["ms"] / 1000)


def configure_logging() -> None:
    """The service's log: JSON lines, redacted."""
    if any(isinstance(h.formatter, _Json) for h in log.handlers):
        return
    handler = logging.StreamHandler()
    handler.setFormatter(_Json())
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False


class _Json(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        fields = getattr(record, "fields", {})
        line = {"level": record.levelname.lower(), "msg": record.getMessage(), **fields}
        return redact(json.dumps(line, ensure_ascii=False, default=str))


def log_event(message: str, level: int = logging.INFO, **fields: Any) -> None:
    log.log(level, message, extra={"fields": fields})


class Alerts:
    def __init__(
        self,
        config: AlertConfig,
        metrics: Metrics,
        webhook: str | None = None,
        primary: str | None = None,
    ) -> None:
        """`primary`: the first model. A call it didn't answer counts as failed over, also
        when the circuit breaker sent it straight to the fallback."""
        self.config, self.metrics, self.webhook, self.primary = config, metrics, webhook, primary
        self._calls: deque[tuple[float, bool]] = deque()  # (when, failed over)
        self._answers: deque[tuple[float, bool]] = deque()  # (when, don't know)
        self._budget: dict[str, float] = {}
        self.firing: dict[str, dict[str, Any]] = {}
        self._tasks: set[asyncio.Task] = set()

    def record(self, trace: Trace, dont_know: bool, user: str, budget_share: float) -> None:
        now = time.monotonic()
        for event in trace.events:
            if event["type"] == "llm":
                other = self.primary is not None and event.get("model") != self.primary
                self._calls.append((now, bool(event.get("fallback_from")) or other))
            elif event["type"] == "llm_error":
                self._calls.append((now, True))
        self._answers.append((now, dont_know))
        self._budget[user] = budget_share

    def evaluate(self) -> list[dict[str, Any]]:
        """The alerts firing now; a new one is logged and sent."""
        cfg, now = self.config, time.monotonic()
        for window in (self._calls, self._answers):
            while window and window[0][0] < now - cfg.window_s:
                window.popleft()
        current: dict[str, dict[str, Any]] = {}
        calls, failed = len(self._calls), sum(f for _, f in self._calls)
        if calls >= cfg.failover_min_calls and failed / calls >= cfg.failover_share:
            current["ModelFailover"] = {
                "calls": calls,
                "failed_over": failed,
                "share": round(failed / calls, 2),
            }
        for user, share in self._budget.items():
            if share >= cfg.budget_share:
                current[f"BudgetBurn:{user}"] = {"user": user, "share": round(share, 2)}
        answers, unknown = len(self._answers), sum(d for _, d in self._answers)
        if answers >= cfg.dont_know_min and unknown / answers >= cfg.dont_know_share:
            current["DontKnowSpike"] = {
                "answers": answers,
                "dont_know": unknown,
                "share": round(unknown / answers, 2),
            }
        for name, details in current.items():
            if name not in self.firing:
                self._fire(name, details)
        for name in set(self.firing) - set(current):
            self.metrics.alerts.labels(name.split(":")[0]).set(0)
            log_event("alert resolved", logging.INFO, alert=name, state="resolved")
        self.firing = current
        return [{"alert": name, **details} for name, details in current.items()]

    def _fire(self, name: str, details: dict[str, Any]) -> None:
        self.metrics.alerts.labels(name.split(":")[0]).set(1)
        log_event("alert firing", logging.WARNING, alert=name, state="firing", **details)
        if self.webhook:  # in the background: an alert must not slow the request down
            task = asyncio.get_running_loop().create_task(self._post({"alert": name, **details}))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def _post(self, payload: dict[str, Any]) -> None:
        try:
            async with httpx.AsyncClient(timeout=3) as client:
                await client.post(self.webhook, json=payload)
        except httpx.HTTPError as e:
            log_event("alert webhook failed", logging.WARNING, alert=payload["alert"], error=str(e))
