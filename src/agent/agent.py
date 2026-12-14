"""The agent's loop: the model decides, per step, whether to call tools or answer.

    reply = await agent.ask(conversation, "Чи можна працювати віддалено в Proxet?")
    if reply.pending:                       # an action waits for a person
        reply = await agent.confirm(conversation, approve=True)

The model is told today's date (in Kyiv): its own sense of the date is older than the newest
documents, which it would otherwise set aside as "dated after today".

One question runs within agent.yaml's limits: steps (calls to the model), tool calls, tokens,
dollars and time. A limit stops the search, not the answer: the model writes what it found,
marked as partial (with `reserve_tokens` kept for that), and the trace records the reason.
Every stop has a reason: answered, needs_confirmation, max_steps, max_tokens, max_usd,
timeout or model_unavailable.

The model's tool calls go to the executor (agent/executor.py), which enforces the rules. An
action that needs confirmation pauses the conversation; `confirm` resumes it with the action
run or refused, and the model writes the final message.
"""

import asyncio
import json
import re
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone, tzinfo
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

from agent.config import PROMPTS, AgentConfig
from agent.executor import Executor, Outcome, PendingAction, Source, Sources
from agent.llm import ChatModel, Completion, ModelUnavailable
from agent.memory import History, LongTermMemory, Turn
from agent.tools import Tool, ToolContext
from agent.trace import Trace, preview

OnEvent = Callable[[dict[str, Any]], Awaitable[None]] | None
_CITATION = re.compile(r"\[(S\d+(?:\s*[,;]\s*S\d+)*)\]")
UNAVAILABLE = {
    "uk": "Модель зараз недоступна, тож я не можу відповісти. Спробуйте, будь ласка, пізніше.",
    "en": "The model is unavailable right now, so I can't answer. Please try again later.",
}
try:
    KYIV: tzinfo = ZoneInfo("Europe/Kyiv")
except ZoneInfoNotFoundError:  # a slim image without the tz database: Kyiv's winter time
    KYIV = timezone(timedelta(hours=2))


def today() -> date:
    """Kyiv's date: the documents and their rules are Ukrainian."""
    return datetime.now(KYIV).date()


@dataclass
class Prompt:
    version: str
    system: str
    stop_note: str  # appended when a limit stops the search
    language_note: str = ""  # after the question, when the user saved a language (v3)
    placeholder_note: str = ""  # after the question, when the service masked personal data (v4)
    date_note: str = ""  # after the system prompt: today's date (v5, v6)

    @classmethod
    def load(cls, version: str) -> "Prompt":
        data = yaml.safe_load((PROMPTS / f"system_{version}.yaml").read_text("utf-8"))
        return cls(
            data["version"],
            data["system"].strip(),
            data["stop_note"].strip(),
            data.get("language_note", "").strip(),
            data.get("placeholder_note", "").strip(),
            data.get("date_note", "").strip(),
        )


@dataclass
class Paused:
    messages: list[dict[str, Any]]
    pending: PendingAction
    question: str


@dataclass
class Conversation:
    user_id: str
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    history: History = field(default_factory=History)
    sources: Sources = field(default_factory=Sources)
    approved: set[str] = field(default_factory=set)
    paused: Paused | None = None
    done: dict[str, PendingAction] = field(default_factory=dict)  # confirmed actions, by id
    last: dict[str, Any] = field(default_factory=dict)  # the last answer, for feedback
    vault: dict[str, str] = field(default_factory=dict)  # placeholder -> personal data

    def to_json(self) -> dict[str, Any]:
        """Everything a later request needs (the service keeps it in Redis)."""
        paused = self.paused
        return {
            "user_id": self.user_id,
            "id": self.id,
            "turns": [asdict(turn) for turn in self.history.turns],
            "summary": self.history.summary,
            "sources": {ref: asdict(source) for ref, source in self.sources.by_ref.items()},
            "source_keys": self.sources._by_key,
            "approved": sorted(self.approved),
            "paused": paused
            and {
                "messages": paused.messages,
                "pending": asdict(paused.pending),
                "question": paused.question,
            },
            "done": {key: asdict(action) for key, action in self.done.items()},
            "last": self.last,
            "vault": self.vault,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "Conversation":
        paused = data.get("paused")
        return cls(
            user_id=data["user_id"],
            id=data["id"],
            history=History([Turn(**t) for t in data["turns"]], list(data["summary"])),
            sources=Sources(
                {ref: Source(**source) for ref, source in data["sources"].items()},
                dict(data["source_keys"]),
            ),
            approved=set(data["approved"]),
            paused=paused
            and Paused(paused["messages"], PendingAction(**paused["pending"]), paused["question"]),
            done={key: PendingAction(**action) for key, action in data["done"].items()},
            last=data["last"],
            vault=data.get("vault", {}),
        )


@dataclass
class Reply:
    text: str
    status: str  # answered, needs_confirmation, stopped (a limit), unavailable
    stop_reason: str
    trace: Trace
    sources: list[Source] = field(default_factory=list)
    pending: PendingAction | None = None

    @property
    def partial(self) -> bool:
        return self.status == "stopped"


class Agent:
    def __init__(
        self,
        config: AgentConfig,
        model: ChatModel,
        tools: list[Tool],
        executor: Executor,
        memory: LongTermMemory,
        *,
        prompt: Prompt | None = None,
        traces: Path | None = None,
        redact: Callable[[str], str] | None = None,
        unmask: Callable[[str, dict[str, str]], str] | None = None,
        clock: Callable[[], date] = today,
    ) -> None:
        self.config, self.model, self.executor, self.memory = config, model, executor, memory
        self.tools = tools
        self.specs = [tool.spec() for tool in tools]
        self.prompt = prompt or Prompt.load(config.prompts.system)
        self.traces, self.redact, self.unmask = traces, redact, unmask
        self.clock = clock

    # --- the public API ---------------------------------------------------------------------

    async def ask(self, conversation: Conversation, text: str, on_event: OnEvent = None) -> Reply:
        """`on_event` gets {"type": "tools", "names": [...]} before tools run and
        {"type": "token", "text": ...} as the answer streams (the service's SSE)."""
        if conversation.paused is not None:  # a new message instead of a yes or no
            paused, conversation.paused = conversation.paused, None
            note = f"(I asked to confirm: {paused.pending.summary()}. It was not confirmed.)"
            conversation.history.add(Turn(paused.question, note), self.config.memory.history_tokens)
        trace = self._trace(conversation, text)
        messages = self._messages(conversation, trace) + [{"role": "user", "content": text}]
        language = self.memory.language(conversation.user_id, text)
        if language and self.prompt.language_note:
            # After the question: in the system prompt alone, the question's own language
            # won most of the time (task m02).
            note = self.prompt.language_note.format(language=language)
            messages.append({"role": "system", "content": note})
        if self.unmask is not None and conversation.vault and self.prompt.placeholder_note:
            # Only the service masks. Without the note the model took "[EMAIL_1]" for a
            # template's blank and asked for a real address instead of proposing the report.
            names = ", ".join(sorted(conversation.vault))  # the placeholders, never the values
            note = self.prompt.placeholder_note.format(placeholders=names)
            messages.append({"role": "system", "content": note})
        return await self._run(conversation, messages, trace, question=text, on_event=on_event)

    async def confirm(
        self,
        conversation: Conversation,
        approve: bool,
        action_id: str | None = None,
        on_event: OnEvent = None,
    ) -> Reply:
        """The person's answer to the paused action. The same confirmation sent again (a
        client that retries, a double click) runs the action again with its idempotency
        key, which returns the first result: nothing is sent twice."""
        paused = conversation.paused
        if paused is None or (action_id and action_id != paused.pending.id):
            if approve and action_id in conversation.done:
                return await self._replay(conversation, conversation.done[action_id])
            raise ValueError("nothing waits for confirmation")
        conversation.paused = None
        answer = "yes" if approve else "no"
        trace = self._trace(conversation, f"({answer}) {paused.pending.summary()}")
        trace.event("confirmation", action=paused.pending.summary(), approved=approve)
        if approve:
            conversation.approved.add(paused.pending.id)
            conversation.done[paused.pending.id] = paused.pending
            outcome = await self._execute(
                conversation, [_call(paused.pending)], trace, deadline=self._deadline()
            )
            content = outcome[0].content
        else:
            content = _not_confirmed("the user said no")
        messages = paused.messages + [_tool_message(paused.pending.call_id, content)]
        return await self._run(
            conversation, messages, trace, question=paused.question, on_event=on_event
        )

    async def _replay(self, conversation: Conversation, action: PendingAction) -> Reply:
        trace = self._trace(conversation, f"(yes, again) {action.summary()}")
        trace.event("confirmation", action=action.summary(), approved=True, repeated=True)
        [outcome] = await self._execute(conversation, [_call(action)], trace, self._deadline())
        try:
            receipt = json.loads(outcome.content)
        except json.JSONDecodeError:
            receipt = {}
        if receipt.get("status") == "already_sent":
            text = (
                f"This was already done ({receipt['message_id']}, {receipt['sent_at']}); "
                "it was not sent again."
            )
        else:
            text = f"The repeated confirmation returned: {outcome.content}"
        trace.event("answer", text=text)
        trace.stop("answered")
        self._save(trace)
        return Reply(text, "answered", "answered", trace)

    # --- the loop ---------------------------------------------------------------------------

    async def _run(
        self,
        conversation: Conversation,
        messages: list[dict],
        trace: Trace,
        *,
        question: str,
        on_event: OnEvent = None,
    ) -> Reply:
        limits = self.config.limits
        deadline = self._deadline()
        while True:
            reason = self._limit_reached(trace, deadline)
            if reason:
                return await self._finish(conversation, messages, trace, question, reason, on_event)
            try:
                completion = await self.model.complete(
                    messages,
                    self.specs,
                    timeout_s=max(1.0, min(limits.llm_timeout_s, deadline - time.monotonic())),
                    on_text=_tokens(on_event),
                )
            except ModelUnavailable as e:
                trace.event("llm_error", error=str(e))
                return self._unavailable(conversation, trace, question)
            self._count(trace, completion)
            messages.append(completion.message)
            if not completion.tool_calls:
                return self._answered(conversation, trace, question, completion.text, "answered")
            if on_event is not None:
                await on_event(
                    {"type": "tools", "names": [c.function.name for c in completion.tool_calls]}
                )
            outcomes = await self._execute(conversation, completion.tool_calls, trace, deadline)
            pending = next((o.pending for o in outcomes if o.pending), None)
            for outcome in outcomes:
                if outcome.pending is None:
                    messages.append(_tool_message(outcome.call_id, outcome.content))
            if pending is not None:
                conversation.paused = Paused(messages, pending, question)
                trace.stop("needs_confirmation", action=pending.summary())
                self._save(trace)
                return Reply(
                    _confirmation_question(pending, question),
                    "needs_confirmation",
                    "needs_confirmation",
                    trace,
                    pending=pending,
                )

    def _limit_reached(self, trace: Trace, deadline: float) -> str | None:
        """Checked before each call. The next call is expected to cost what the last one did,
        and the final answer needs its reserve after it: stop now if both don't fit."""
        limits = self.config.limits
        if trace.steps >= limits.max_steps:
            return "max_steps"
        if trace.tokens + trace.last_step_tokens + limits.reserve_tokens > limits.max_tokens:
            return "max_tokens"
        if trace.cost_usd + 2 * trace.last_step_cost > limits.max_usd:
            return "max_usd"
        if time.monotonic() >= deadline - 5:
            return "timeout"
        return None

    async def _execute(
        self, conversation: Conversation, calls: list[Any], trace: Trace, deadline: float
    ) -> list[Outcome]:
        """Read-only calls run together; actions run one at a time, after them."""
        context = ToolContext(conversation.id, conversation.user_id)
        user_text = "\n".join(
            [
                conversation.history.user_text(),
                trace.question,
                self.memory.prompt(conversation.user_id),
            ]
        )
        unmask = None
        if self.unmask is not None:
            user_text = self.unmask(user_text, conversation.vault)
            unmask = lambda text: self.unmask(text, conversation.vault)  # noqa: E731

        async def run(call: Any) -> Outcome:
            return await self.executor.run(
                call,
                trace=trace,
                context=context,
                sources=conversation.sources,
                approved=conversation.approved,
                user_text=user_text,
                deadline=deadline,
                unmask=unmask,
            )

        actions = {
            c.id
            for c in calls
            if getattr(self.executor.tools.get(c.function.name), "action", False)
        }
        reads = await asyncio.gather(*(run(c) for c in calls if c.id not in actions))
        outcomes = {o.call_id: o for o in reads}
        waiting = False
        for call in (c for c in calls if c.id in actions):
            if waiting:  # one action waits at a time; the model can ask again after it
                outcomes[call.id] = Outcome(
                    call.id, call.function.name, "deferred", _not_confirmed("one action at a time")
                )
                continue
            outcomes[call.id] = await run(call)
            waiting = outcomes[call.id].pending is not None
        return [outcomes[c.id] for c in calls]

    async def _finish(
        self,
        conversation: Conversation,
        messages: list,
        trace: Trace,
        question: str,
        reason: str,
        on_event: OnEvent = None,
    ) -> Reply:
        """A limit stopped the search: one last call, without tools, for the best partial
        answer; if even that fails, what was found, listed."""
        trace.event(
            "limit",
            reason=reason,
            steps=trace.steps,
            tokens=trace.tokens,
            cost_usd=round(trace.cost_usd, 5),
        )
        note = self.prompt.stop_note.format(reason=_REASONS.get(reason, reason))
        try:
            if reason == "timeout":
                raise ModelUnavailable("no time left")
            completion = await self.model.complete(
                [*messages, {"role": "system", "content": note}],
                self.specs,
                tool_choice="none",
                max_tokens=min(2500, self.config.limits.reserve_tokens),
                timeout_s=self.config.limits.llm_timeout_s,
                on_text=_tokens(on_event),
            )
            self._count(trace, completion)
            text = completion.text
        except ModelUnavailable:
            text = ""
        if not text.strip():
            found = ", ".join(f"[{s.ref}] {s.title}" for s in conversation.sources.by_ref.values())
            why = _REASONS.get(reason, reason)
            text = f"I had to stop ({why}). What I found so far: {found or 'nothing yet'}."
        return self._answered(conversation, trace, question, text, reason, status="stopped")

    def _answered(
        self,
        conversation: Conversation,
        trace: Trace,
        question: str,
        text: str,
        reason: str,
        *,
        status: str = "answered",
    ) -> Reply:
        text = text.strip()
        refs = list(
            dict.fromkeys(
                r.strip() for group in _CITATION.findall(text) for r in re.split(r"[,;]", group)
            )
        )
        sources = [conversation.sources.by_ref[r] for r in refs if r in conversation.sources.by_ref]
        trace.event("answer", text=preview(text, 1500), cited=[f"{s.ref}={s.id}" for s in sources])
        trace.stop(reason)
        folded = conversation.history.add(
            Turn(question, text, [s.id for s in sources]), self.config.memory.history_tokens
        )
        if folded:
            trace.event("memory", folded_into_summary=folded)
        conversation.last = {
            "trace_id": trace.trace_id,
            "question": question,
            "answer": text,
            "documents": [s.id for s in sources if s.kind in ("passage", "part")],
        }
        self._save(trace)
        return Reply(text, status, reason, trace, sources)

    def _unavailable(self, conversation: Conversation, trace: Trace, question: str) -> Reply:
        language = "uk" if re.search(r"[а-яіїєґ]", question.lower()) else "en"
        trace.stop("model_unavailable")
        self._save(trace)
        return Reply(UNAVAILABLE[language], "unavailable", "model_unavailable", trace)

    # --- helpers ----------------------------------------------------------------------------

    def _messages(self, conversation: Conversation, trace: Trace) -> list[dict[str, Any]]:
        parts = [self.prompt.system]
        if self.prompt.date_note:
            # Not told the date, the model took its own (January 2026) for today and set the
            # resolution of 30 May 2026 aside as "dated after today" (a04 and a06, 10 December).
            # After the system prompt, so that its cached prefix stays the same from day to day.
            parts.append(self.prompt.date_note.format(today=self.clock().isoformat()))
        if facts := self.memory.prompt(conversation.user_id):
            parts.append(facts)
        if conversation.history.summary:
            parts.append(
                "Earlier in this conversation:\n" + "\n".join(conversation.history.summary)
            )
        trace.event(
            "memory",
            facts=len(self.memory.facts(conversation.user_id)),
            turns=len(conversation.history.turns),
            summary_lines=len(conversation.history.summary),
        )
        system = {"role": "system", "content": "\n\n".join(parts)}
        return [system, *conversation.history.messages()]

    def _trace(self, conversation: Conversation, question: str) -> Trace:
        trace = Trace(
            question, conversation.id, conversation.user_id, redact=self.redact or (lambda s: s)
        )
        trace.event(
            "start",
            prompt=self.prompt.version,
            tools_prompt=self.config.prompts.tools,
            models=self.model.models,
            limits=self.config.limits.model_dump(),
        )
        return trace

    def _count(self, trace: Trace, completion: Completion) -> None:
        trace.steps += 1
        trace.count(completion.input_tokens, completion.output_tokens, completion.cost_usd)
        trace.last_step_tokens = completion.input_tokens + completion.output_tokens
        trace.last_step_cost = completion.cost_usd
        trace.event(
            "llm",
            step=trace.steps,
            model=completion.model,
            ms=round(1000 * completion.latency_s),
            input_tokens=completion.input_tokens,
            output_tokens=completion.output_tokens,
            cost_usd=round(completion.cost_usd, 6),
            finish=completion.finish_reason,
            tool_calls=[c.function.name for c in completion.tool_calls],
            text=preview(completion.text, 300) if completion.text else None,
            fallback_from=completion.fallback_from or None,
        )

    def _deadline(self) -> float:
        return time.monotonic() + self.config.limits.request_timeout_s

    def _save(self, trace: Trace) -> None:
        if self.traces is not None:
            trace.save(self.traces)


def _tokens(on_event: OnEvent) -> Callable[[str], Awaitable[None]] | None:
    if on_event is None:
        return None
    return lambda text: on_event({"type": "token", "text": text})


_REASONS = {
    "max_steps": "the step limit",
    "max_tokens": "the token budget",
    "max_usd": "the cost budget",
    "timeout": "the time limit",
}


def _call(action: PendingAction) -> SimpleNamespace:
    """The action as the tool call the model made, to run it again."""
    function = SimpleNamespace(name=action.tool, arguments=json.dumps(action.args))
    return SimpleNamespace(id=action.call_id, function=function)


def _tool_message(call_id: str, content: str) -> dict[str, Any]:
    return {"role": "tool", "tool_call_id": call_id, "content": content}


def _not_confirmed(why: str) -> str:
    return json.dumps(
        {
            "error": "not_confirmed",
            "message": f"Not run: {why}. Nothing was sent.",
            "advice": "Tell the user it was not done.",
        }
    )


def _confirmation_question(pending: PendingAction, question: str) -> str:
    if re.search(r"[а-яіїєґ]", question.lower()):
        return f"Підтвердіть, будь ласка: {pending.summary('uk')}? (так/ні)"
    return f"Please confirm: {pending.summary()}? (yes/no)"
