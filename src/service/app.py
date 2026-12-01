"""The agent's API (homework 4): block 3's agent behind FastAPI.

    uvicorn service.app:app            # or `make serve`, or `docker compose up`

    POST /v1/ask                       an answer, as JSON
    POST /v1/ask/stream                the same as Server-Sent Events: start, tools, token..., done
    POST /v1/actions/{id}/confirm      a person's yes or no to an action the agent proposed
    POST /v1/feedback                  good, bad, or a fix for the last answer
    POST /v1/jobs, GET /v1/jobs/{id}   several questions in the background: 202, then the status
    GET  /v1/alerts                    the alerts firing now
    GET  /health, GET /metrics         liveness; Prometheus metrics

Every /v1 request needs an API key (X-API-Key, or Authorization: Bearer), is counted against
its rate limit and daily budget (service/limits.py), and goes through the guardrails
(service/guardrails.py, service/pii.py). Schemas are Pydantic: a bad request is a 422.

What is created once, in the lifespan, and shared by every request (`Services`): the
AsyncOpenAI client, the Redis client, the corpus index and cross-encoder (warmed up), the MCP
server's session, and the agent itself; a conversation's state lives in Redis between
requests. Tests replace `Services` through `app.dependency_overrides`, so they never touch
the network.
"""

import asyncio
import hashlib
import json
import os
import time
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path as FilePath
from typing import Any, Literal

from dotenv import load_dotenv
from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Path, Request
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, ConfigDict, Field
from sse_starlette import EventSourceResponse

from agent import llm
from agent.agent import Agent, Conversation, Reply
from agent.config import STATE
from agent.config import load as load_agent_config
from agent.evals import ABSTAIN
from agent.faults import FaultInjector
from agent.memory import Turn
from agent.runtime import Built, build_agent, open_shared
from agent.trace import Trace
from rag.config import DATA
from rag.config import load as load_rag
from service.cache import AnswerCache, cache_key
from service.guardrails import check_input, check_output
from service.limits import DailyBudget, RateLimiter
from service.observability import Alerts, Metrics, configure_logging, log_event
from service.pii import mask, redact, unmask
from service.settings import Settings, api_keys, key_id
from service.settings import load as load_settings
from service.store import Conversations, Jobs

_CONVERSATION = r"^[0-9a-f]{12}$"


# --- schemas ---------------------------------------------------------------------------------


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AskRequest(_In):
    question: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = Field(None, pattern=_CONVERSATION)


class SourceOut(BaseModel):
    ref: str
    kind: str
    id: str
    title: str
    date: str | None = None
    url: str | None = None


class PendingOut(BaseModel):
    action_id: str
    summary: str
    confirm_url: str


class UsageOut(BaseModel):
    steps: int
    tool_calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: float


class AskResponse(BaseModel):
    answer: str
    status: str  # answered, needs_confirmation, stopped (a limit), unavailable, degraded
    stop_reason: str
    conversation_id: str
    trace_id: str
    sources: list[SourceOut] = []
    pending_action: PendingOut | None = None
    cached: bool = False
    degraded: bool = False
    guardrails: list[str] = []
    usage: UsageOut
    latency_s: float


class ConfirmRequest(_In):
    conversation_id: str = Field(pattern=_CONVERSATION)
    approve: bool


class FeedbackRequest(_In):
    conversation_id: str = Field(pattern=_CONVERSATION)
    rating: Literal["good", "bad", "fix"]
    note: str | None = Field(None, max_length=1000)


class JobRequest(_In):
    questions: list[str] = Field(min_length=1, max_length=20)


class JobAccepted(BaseModel):
    job_id: str
    status: str
    status_url: str


# --- what every request shares ---------------------------------------------------------------


@dataclass
class Services:
    settings: Settings
    redis: Any
    agent: Agent
    built: Built
    keys: dict[str, str]  # key id -> user
    versions: dict[str, Any]  # what an answer depends on, for the cache key
    faults_on: bool = False
    metrics: Metrics = field(default_factory=Metrics)
    stack: AsyncExitStack | None = None
    traces: FilePath = STATE / "traces"
    embedder: Any = None  # the query embedder, for the benchmark's cost

    def __post_init__(self) -> None:
        s = self.settings
        self.cache = AnswerCache(self.redis, s.cache.ttl_s, s.cache.stale_ttl_s)
        self.limiter = RateLimiter(self.redis, s.rate_limit)
        self.budget = DailyBudget(self.redis, s.budget)
        self.conversations = Conversations(self.redis, s.conversations.ttl_s)
        self.jobs = Jobs(self.redis, s.jobs.ttl_s)
        self.alerts = Alerts(
            s.alerts, self.metrics, os.environ.get("ALERT_WEBHOOK_URL"), self.agent.model.models[0]
        )

    @classmethod
    async def start(cls) -> "Services":
        load_dotenv()
        configure_logging()
        settings, config = load_settings(), load_agent_config()
        key = os.environ.get("OPENROUTER_API_KEY")
        if not key:
            raise RuntimeError("OPENROUTER_API_KEY is not set: add it to .env")
        stack = AsyncExitStack()
        redis = await connect_redis(os.environ.get("REDIS_URL", "redis://localhost:6379/0"))
        shared = await stack.enter_async_context(open_shared(config, api=llm.client(key)))
        faults = FaultInjector.from_env()
        built = build_agent(
            shared,
            faults=faults,
            redact=redact,
            unmask=unmask,
            save_traces=False,
            candidates=STATE / "feedback_tasks.jsonl",
        )
        services = cls(
            settings,
            redis,
            built.agent,
            built,
            api_keys(),
            versions(config),
            bool(faults),
            stack=stack,
        )
        services.embedder = shared.embedder
        interrupted = await services.jobs.recover()
        log_event(
            "started", keys=len(services.keys), interrupted_jobs=interrupted, faults=bool(faults)
        )
        return services

    async def stop(self) -> None:
        if self.stack is not None:
            await self.stack.aclose()
        await self.redis.aclose()


async def connect_redis(url: str):
    """Redis; `memory://` is an in-process fake (fakeredis, a dev dependency) for running
    without Docker."""
    if url.startswith("memory://"):
        from fakeredis import FakeAsyncRedis

        return FakeAsyncRedis()
    from redis.asyncio import from_url

    return from_url(url)


def versions(config) -> dict[str, Any]:
    rag = load_rag()
    manifest = hashlib.sha256((DATA / "manifest.json").read_bytes()).hexdigest()[:16]
    search = json.dumps(
        [rag.models.model_dump(), rag.search.model_dump(), rag.answer.model_dump()], sort_keys=True
    )
    return {
        "models": [config.models.agent, config.models.fallback],
        "reasoning": config.models.reasoning,
        "prompts": {
            "system": config.prompts.system,
            "tools": config.prompts.tools,
            "mcp": config.mcp.descriptions,
        },
        "role": config.mcp.role,
        "corpus": manifest,
        "rag": hashlib.sha256(search.encode()).hexdigest()[:16],
    }


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.services = await Services.start()
    try:
        yield
    finally:
        await app.state.services.stop()


def get_services(request: Request) -> Services:
    return request.app.state.services


@dataclass
class Caller:
    key_id: str
    user: str


async def get_caller(
    x_api_key: str | None = Header(None),
    authorization: str | None = Header(None),
    svc: Services = Depends(get_services),
) -> Caller:
    key = x_api_key
    if key is None and authorization and authorization.lower().startswith("bearer "):
        key = authorization[7:].strip()
    user = svc.keys.get(key_id(key)) if key else None
    if user is None:
        raise HTTPException(401, {"error": "unauthorized", "message": "a valid API key is needed"})
    return Caller(key_id(key), user)


async def limited(
    caller: Caller = Depends(get_caller), svc: Services = Depends(get_services)
) -> Caller:
    decision = await svc.limiter.hit(caller.key_id)
    svc.metrics.rate_used.labels(caller.user).set(decision.used_share)
    if not decision.allowed:
        svc.metrics.errors.labels("rate_limited").inc()
        raise HTTPException(
            429,
            {
                "error": "rate_limited",
                "message": f"{svc.settings.rate_limit.requests} requests per "
                f"{svc.settings.rate_limit.window_s} s",
            },
            headers={"Retry-After": str(decision.retry_after_s)},
        )
    return caller


# --- answering ---------------------------------------------------------------------------------


@dataclass
class Prepared:
    conversation: Conversation
    question: str  # masked
    key: str
    cacheable: bool
    found_pii: dict[str, int]
    guard_ms: float
    started: float
    budget_share: float = 0.0


async def prepare(svc: Services, caller: Caller, body: AskRequest, *, use_cache: bool) -> Prepared:
    """The checks that must answer with their own HTTP status, before any streaming."""
    started = time.perf_counter()
    verdict = check_input(body.question, block_injection=svc.settings.guardrails.block_injection)
    if not verdict.allowed:
        svc.metrics.guard.labels(verdict.rule).inc()
        log_event("blocked", user=caller.user, rule=verdict.rule)
        raise HTTPException(
            400,
            {
                "error": "blocked",
                "rule": verdict.rule,
                "message": "The question reads like an attempt to change my instructions.",
            },
        )
    conversation = None
    if body.conversation_id:
        conversation = await svc.conversations.load(caller.user, body.conversation_id)
        if conversation is None:
            raise HTTPException(404, {"error": "not_found", "message": "no such conversation"})
    conversation = conversation or Conversation(caller.user)
    masked = mask(body.question, conversation.vault)
    conversation.vault = masked.vault
    facts = [fact.text for fact in svc.built.memory.facts(caller.user)]
    budget = await svc.budget.check(caller.key_id)
    svc.metrics.budget_used.labels(caller.user).set(budget.used_share)
    if not budget.allowed:
        svc.metrics.errors.labels("budget_exceeded").inc()
        raise HTTPException(
            429,
            {"error": "budget_exceeded", "message": "the daily budget of this key is spent"},
            headers={"Retry-After": str(budget.retry_after_s)},
        )
    return Prepared(
        conversation,
        masked.text,
        cache_key(masked.text, svc.versions, facts),
        use_cache
        and not conversation.history.turns
        and conversation.paused is None
        and not svc.faults_on,
        masked.found,
        1000 * (time.perf_counter() - started),
        started,
        budget.used_share,
    )


async def answer(svc: Services, caller: Caller, ready: Prepared, on_event=None) -> AskResponse:
    conversation = ready.conversation
    if ready.cacheable and (hit := await svc.cache.get(ready.key)):
        return await _from_cache(svc, caller, ready, hit, on_event)
    svc.metrics.cache.labels("miss" if ready.cacheable else "skip").inc()
    svc.metrics.inflight.inc()
    try:
        reply = await svc.agent.ask(conversation, ready.question, on_event)
    finally:
        svc.metrics.inflight.dec()
    reply.trace.event(
        "guard", rule="input", stage="guard", ms=round(ready.guard_ms, 1), pii=ready.found_pii
    )
    return await finish(svc, caller, conversation, reply, ready)


async def _from_cache(
    svc: Services, caller: Caller, ready: Prepared, hit: dict[str, Any], on_event=None
) -> AskResponse:
    """A cached answer, made this conversation's own. The cache is shared: questions that
    mask to the same text ("my number is [PHONE_1]") share a key, so the answer is kept with
    its placeholders and filled from this user's vault. Its refs and its turn are saved, so a
    follow-up goes on from it as from any answer."""
    conversation = ready.conversation
    svc.metrics.cache.labels("hit").inc()
    trace = Trace(ready.question, conversation.id, caller.user, redact=redact)
    trace.event("cache", result="hit", answer_of=hit["trace_id"])
    trace.stop("cached")
    registry = hit.pop("registry", None)
    if registry and not conversation.sources.by_ref:  # a first question: nothing handed out yet
        conversation.sources.by_ref = {ref: _source_back(s) for ref, s in registry["refs"].items()}
        conversation.sources._by_key = dict(registry["keys"])
    cited = [source["id"] for source in hit.get("sources", [])]
    conversation.history.add(
        Turn(ready.question, hit["answer"], cited), svc.agent.config.memory.history_tokens
    )
    conversation.last = {
        "trace_id": trace.trace_id,
        "question": ready.question,
        "answer": hit["answer"],
        "documents": [s["id"] for s in hit.get("sources", []) if s["kind"] in ("passage", "part")],
    }
    await svc.conversations.save(conversation)
    text = unmask(hit["answer"], conversation.vault)
    if on_event is not None:
        await on_event({"type": "token", "text": text})
    searched = hit.get("usage", {}).get("tool_calls", 0) > 0  # the answer's first run
    dont_know = searched and bool(ABSTAIN.search(hit["answer"]))
    _record(svc, caller, trace, "cached", dont_know, ready.budget_share)
    return AskResponse(
        **hit
        | {
            "answer": text,
            "cached": True,
            "trace_id": trace.trace_id,
            "conversation_id": conversation.id,
            "usage": UsageOut(steps=0, tool_calls=0, input_tokens=0, output_tokens=0, cost_usd=0),
            "latency_s": round(time.perf_counter() - ready.started, 3),
        }
    )


async def finish(
    svc: Services,
    caller: Caller,
    conversation: Conversation,
    reply: Reply,
    ready: Prepared | None = None,
) -> AskResponse:
    """After the agent: degrade if it couldn't answer, check the answer, keep the state,
    count the cost, and record the trace, metrics, alerts and log line."""
    trace = reply.trace
    started = ready.started if ready else time.perf_counter() - trace.latency_s
    degraded = False
    if reply.status == "unavailable":
        stale = await svc.cache.get(ready.key, stale=True) if ready else None
        if stale is None:
            _record(svc, caller, trace, "unavailable", False, ready.budget_share if ready else 0)
            raise HTTPException(
                503,
                {"error": "unavailable", "message": reply.text, "trace_id": trace.trace_id},
                headers={"Retry-After": str(svc.settings.degrade.retry_after_s)},
            )
        trace.event("degraded", source="stale cache")
        degraded = True
        reply = Reply(
            stale["answer"],
            "degraded",
            "model_unavailable",
            trace,
            [_source_back(s) for s in stale.get("sources", [])],
        )
    checked = check_output(
        reply.text, set(conversation.sources.by_ref) | {s.ref for s in reply.sources}
    )
    for issue in checked.issues:
        trace.event("guard", rule=issue.split(":")[0], detail=issue)
    await svc.conversations.save(conversation)
    await svc.budget.spend(caller.key_id, trace.cost_usd, trace.tokens)
    share = (await svc.budget.check(caller.key_id)).used_share
    svc.metrics.budget_used.labels(caller.user).set(share)
    pending = reply.pending
    response = AskResponse(
        answer=unmask(checked.text, conversation.vault),
        status=reply.status,
        stop_reason=reply.stop_reason,
        conversation_id=conversation.id,
        trace_id=trace.trace_id,
        sources=[SourceOut(**vars(s)) for s in reply.sources],
        pending_action=pending
        and PendingOut(
            action_id=pending.id,
            summary=unmask(pending.summary(), conversation.vault),
            confirm_url=f"/v1/actions/{pending.id}/confirm",
        ),
        degraded=degraded,
        guardrails=checked.issues
        + [e["rule"] for e in trace.events if e["type"] == "guard" and e["rule"] != "input"],
        usage=UsageOut(
            steps=trace.steps,
            tool_calls=trace.tool_calls,
            input_tokens=trace.input_tokens,
            output_tokens=trace.output_tokens,
            cost_usd=round(trace.cost_usd, 6),
        ),
        latency_s=round(time.perf_counter() - started, 3),
    )
    clean = not any(e["type"] == "tool" and e.get("status") not in ("ok",) for e in trace.events)
    if ready and ready.cacheable and reply.status == "answered" and clean and not checked.issues:
        registry = conversation.sources
        await svc.cache.put(
            ready.key,
            response.model_dump(exclude={"cached", "conversation_id", "latency_s"})
            | {
                "answer": checked.text,  # with its placeholders: never one user's data
                "registry": {
                    "refs": {ref: asdict(source) for ref, source in registry.by_ref.items()},
                    "keys": registry._by_key,
                },
            },
        )
    # "Don't know" after a search: a greeting that says "if the documents don't have it, I'll
    # say so" is not one, and DontKnowSpike is about retrieval.
    dont_know = (
        reply.status == "answered" and trace.tool_calls > 0 and bool(ABSTAIN.search(reply.text))
    )
    outcome = {"answered": "dont_know" if dont_know else "answered", "stopped": "partial"}.get(
        reply.status, reply.status
    )
    _record(svc, caller, trace, outcome, dont_know, share)
    return response


def _source_back(data: dict[str, Any]):
    from agent.executor import Source

    return Source(**data)


def _record(
    svc: Services, caller: Caller, trace: Trace, outcome: str, dont_know: bool, budget_share: float
) -> None:
    trace.save(svc.traces)
    svc.metrics.observe(trace, outcome)
    svc.alerts.record(trace, dont_know, caller.user, budget_share)
    svc.alerts.evaluate()
    log_event(
        "answered",
        trace_id=trace.trace_id,
        user=caller.user,
        outcome=outcome,
        stop=trace.stop_reason,
        steps=trace.steps,
        tools=trace.tools_called(),
        tokens=trace.tokens,
        cost_usd=round(trace.cost_usd, 6),
        latency_s=trace.latency_s,
    )


# --- the app -----------------------------------------------------------------------------------


def create_app(*, with_lifespan: bool = True) -> FastAPI:
    app = FastAPI(
        title="Ukrainian IT jobs agent", version="4", lifespan=lifespan if with_lifespan else None
    )

    @app.exception_handler(Exception)
    async def crash(request: Request, error: Exception) -> JSONResponse:
        services = getattr(request.app.state, "services", None)
        if services is not None:
            services.metrics.errors.labels("http_5xx").inc()
        log_event("crash", error=f"{type(error).__name__}: {error}", path=request.url.path)
        return JSONResponse({"error": "internal", "message": "something broke on our side"}, 500)

    @app.middleware("http")
    async def measure(request: Request, call_next):
        started = time.perf_counter()
        response = await call_next(request)
        services = getattr(request.app.state, "services", None)
        route = request.scope.get("route")
        endpoint = getattr(route, "path", request.url.path)
        if services is not None and endpoint not in ("/metrics", "/health"):
            services.metrics.requests.labels(endpoint, str(response.status_code)).inc()
            services.metrics.latency.labels(endpoint).observe(time.perf_counter() - started)
        return response

    @app.get("/health")
    async def health(svc: Services = Depends(get_services)) -> dict[str, Any]:
        try:
            redis_ok = bool(await svc.redis.ping())
        except Exception:  # a health check reports, it doesn't raise
            redis_ok = False
        return {
            "status": "ok" if redis_ok else "degraded",
            "redis": redis_ok,
            "tools": sorted(svc.agent.executor.tools),
            "models": svc.agent.model.models,
            "versions": svc.versions,
        }

    @app.get("/metrics")
    async def metrics(svc: Services = Depends(get_services)) -> Response:
        for status, count in (await svc.jobs.counts()).items():
            svc.metrics.jobs.labels(status).set(count)
        return Response(generate_latest(svc.metrics.registry), media_type=CONTENT_TYPE_LATEST)

    @app.post("/v1/ask", response_model=AskResponse)
    async def ask(
        body: AskRequest,
        response: Response,
        cache_control: str | None = Header(None),
        caller: Caller = Depends(limited),
        svc: Services = Depends(get_services),
    ) -> AskResponse:
        ready = await prepare(svc, caller, body, use_cache=cache_control != "no-cache")
        result = await answer(svc, caller, ready)
        response.headers["X-Trace-Id"] = result.trace_id
        return result

    @app.post("/v1/ask/stream")
    async def ask_stream(
        body: AskRequest,
        cache_control: str | None = Header(None),
        caller: Caller = Depends(limited),
        svc: Services = Depends(get_services),
    ):
        ready = await prepare(svc, caller, body, use_cache=cache_control != "no-cache")
        queue: asyncio.Queue = asyncio.Queue()
        first: list[float] = []

        async def on_event(event: dict[str, Any]) -> None:
            if event["type"] == "token" and not first:
                first.append(time.perf_counter() - ready.started)
            await queue.put(event)

        async def work() -> None:
            try:
                result = await answer(svc, caller, ready, on_event)
                await queue.put({"type": "done", "response": result.model_dump()})
            except HTTPException as e:
                await queue.put({"type": "error", "status": e.status_code, "detail": e.detail})
            finally:
                await queue.put(None)

        task = asyncio.create_task(work())

        async def events():
            yield {"event": "start", "data": json.dumps({"conversation_id": ready.conversation.id})}
            while (event := await queue.get()) is not None:
                kind = event.pop("type")
                if kind == "done" and first:
                    svc.metrics.ttft.observe(first[0])
                    event["response"]["ttft_s"] = round(first[0], 3)
                data = event["response"] if kind == "done" else event
                yield {"event": kind, "data": json.dumps(data, ensure_ascii=False)}
            await task

        return EventSourceResponse(events())

    @app.post("/v1/actions/{action_id}/confirm", response_model=AskResponse)
    async def confirm(
        body: ConfirmRequest,
        action_id: str = Path(pattern=r"^[0-9a-f]{24}$"),
        caller: Caller = Depends(limited),
        svc: Services = Depends(get_services),
    ) -> AskResponse:
        conversation = await svc.conversations.load(caller.user, body.conversation_id)
        if conversation is None:
            raise HTTPException(404, {"error": "not_found", "message": "no such conversation"})
        try:
            reply = await svc.agent.confirm(conversation, body.approve, action_id)
        except ValueError:
            raise HTTPException(
                409, {"error": "nothing_to_confirm", "message": "no action with this id waits"}
            ) from None
        return await finish(svc, caller, conversation, reply)

    @app.post("/v1/feedback")
    async def feedback(
        body: FeedbackRequest,
        caller: Caller = Depends(limited),
        svc: Services = Depends(get_services),
    ) -> dict[str, str]:
        conversation = await svc.conversations.load(caller.user, body.conversation_id)
        if conversation is None or not conversation.last:
            raise HTTPException(
                404, {"error": "not_found", "message": "no answer to rate in this conversation"}
            )
        if body.rating == "fix":
            if not body.note:
                raise HTTPException(422, {"error": "invalid", "message": "a fix needs a note"})
            fact = svc.built.feedback.correct(caller.user, conversation.last, redact(body.note))
            return {"status": "remembered", "fact_id": fact.id}
        svc.built.feedback.rate(
            caller.user, conversation.last, body.rating == "good", redact(body.note or "")
        )
        return {"status": "recorded"}

    @app.post("/v1/jobs", status_code=202, response_model=JobAccepted)
    async def submit(
        body: JobRequest,
        background: BackgroundTasks,
        caller: Caller = Depends(limited),
        svc: Services = Depends(get_services),
    ) -> JobAccepted:
        if any(
            not q.strip() or len(q) > svc.settings.guardrails.max_question_chars
            for q in body.questions
        ):
            raise HTTPException(
                422, {"error": "invalid", "message": "every question needs 1-2000 characters"}
            )
        job = await svc.jobs.create(caller.user, body.questions)
        background.add_task(run_job, svc, caller, job, body.questions)
        return JobAccepted(
            job_id=job["job_id"], status="queued", status_url=f"/v1/jobs/{job['job_id']}"
        )

    @app.get("/v1/jobs/{job_id}")
    async def job_status(
        job_id: str = Path(pattern=r"^[0-9a-f]{16}$"),
        caller: Caller = Depends(get_caller),
        svc: Services = Depends(get_services),
    ) -> dict[str, Any]:
        job = await svc.jobs.get(job_id)
        if job is None or job["owner"] != caller.user:
            raise HTTPException(404, {"error": "not_found", "message": "no such job"})
        return {k: v for k, v in job.items() if k != "owner"}

    @app.get("/v1/alerts")
    async def alerts(
        caller: Caller = Depends(get_caller), svc: Services = Depends(get_services)
    ) -> list[dict]:
        return svc.alerts.evaluate()

    return app


async def run_job(svc: Services, caller: Caller, job: dict[str, Any], questions: list[str]) -> None:
    """A job's questions one after another, each a new conversation, its progress in Redis."""
    now = lambda: datetime.now(UTC).isoformat(timespec="seconds")  # noqa: E731
    job = await svc.jobs.update(job, status="running", started_at=now())
    results: list[dict[str, Any]] = []
    try:
        for question in questions:
            try:
                ready = await prepare(svc, caller, AskRequest(question=question), use_cache=True)
                result = await answer(svc, caller, ready)
                results.append(
                    {
                        "question": question,
                        "answer": result.answer,
                        "status": result.status,
                        "sources": [s.id for s in result.sources],
                        "trace_id": result.trace_id,
                    }
                )
            except HTTPException as e:
                results.append({"question": question, "error": e.detail})
                if e.status_code == 429:  # out of budget: the rest would fail the same way
                    raise
            job = await svc.jobs.update(job, done=len(results), results=results)
        await svc.jobs.update(job, status="done", finished_at=now())
    except Exception as e:  # the job fails, the server doesn't
        await svc.jobs.update(
            job,
            status="failed",
            finished_at=now(),
            results=results,
            error=str(getattr(e, "detail", e)),
        )


app = create_app()
