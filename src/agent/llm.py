"""The agent's model, asynchronously, through OpenRouter's OpenAI-compatible API: one chat
completion with tools, its tokens and dollars.

Failover: the models are tried in order (agent.yaml: `agent`, then `fallback`). A timeout,
a 5xx, a 429 or a dropped connection moves on to the next model; a 4xx (a bad request) does
not, as another model would fail the same way. A model that failed is skipped for
`cooldown_s` (a circuit breaker), so a provider that is down costs one timeout, not one a
question. When every model fails, `ModelUnavailable`: the caller degrades honestly instead of
answering with a 500.

Faults for the model are injected like the tools', as `model:<name>`:
FAULTS=503:model:openai/gpt-6-luna fails the first model and shows the fallback.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import openai

from agent.faults import FaultInjector, ToolTimeout, ToolUnavailable

BASE_URL = "https://openrouter.ai/api/v1"
_FAILOVER = (
    openai.APITimeoutError,
    openai.APIConnectionError,
    openai.RateLimitError,
    openai.InternalServerError,
    TimeoutError,
    ToolTimeout,
    ToolUnavailable,
)


class ModelUnavailable(Exception):
    pass


@dataclass
class Completion:
    message: dict[str, Any]  # the assistant message, to send back with the next call
    text: str
    tool_calls: list[Any]
    model: str
    finish_reason: str | None
    input_tokens: int
    output_tokens: int
    cost_usd: float
    latency_s: float
    first_token_s: float | None = None  # with streaming (the service), else None
    fallback_from: list[str] = field(default_factory=list)  # models that failed first


def client(api_key: str, *, timeout_s: float = 60) -> openai.AsyncOpenAI:
    """One AsyncOpenAI client, made once and shared (block 4 makes it in the lifespan)."""
    return openai.AsyncOpenAI(base_url=BASE_URL, api_key=api_key, timeout=timeout_s, max_retries=0)


class ChatModel:
    def __init__(
        self,
        api: openai.AsyncOpenAI,
        models: list[str],
        *,
        reasoning: str | None = None,
        faults: FaultInjector | None = None,
        cooldown_s: float = 60,
    ) -> None:
        self.api, self.models = api, [m for m in models if m]
        self.reasoning, self.cooldown_s = reasoning, cooldown_s
        self.faults = faults or FaultInjector()
        self._down_until: dict[str, float] = {}
        self.failovers = 0  # for the service's metrics

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        *,
        tool_choice: str = "auto",
        max_tokens: int = 2500,
        timeout_s: float = 45,
        on_text: Callable[[str], Awaitable[None]] | None = None,
    ) -> Completion:
        """One completion, from the first model that answers. With `on_text` the answer is
        streamed: each piece of text goes to it as it arrives (the service's SSE)."""
        failed: list[str] = []
        now = time.monotonic()
        candidates = [m for m in self.models if self._down_until.get(m, 0) <= now] or self.models
        for model in candidates:
            started = time.monotonic()
            request = self._request(model, messages, tools, tool_choice, max_tokens)
            try:
                if on_text is None:
                    run = lambda r=request: self.api.chat.completions.create(**r)  # noqa: E731
                else:
                    run = lambda r=request, t=started: self._stream(r, on_text, t)  # noqa: E731
                response = await asyncio.wait_for(
                    self.faults.call(f"model:{model}", run), timeout_s
                )
            except _FAILOVER as e:
                self._down_until[model] = time.monotonic() + self.cooldown_s
                failed.append(f"{model}: {type(e).__name__}: {str(e)[:120]}")
                self.failovers += 1
                continue
            if isinstance(response, Completion):
                response.latency_s, response.model = time.monotonic() - started, model
                response.fallback_from = failed
                self._down_until.pop(model, None)
                return response
            if not response.choices:
                failed.append(f"{model}: no choices ({getattr(response, 'error', None)})")
                continue
            self._down_until.pop(model, None)
            return _completion(response, model, time.monotonic() - started, failed)
        raise ModelUnavailable("; ".join(failed) or "no model configured")

    def _request(self, model, messages, tools, tool_choice, max_tokens) -> dict[str, Any]:
        extra: dict[str, Any] = {"usage": {"include": True}}
        if self.reasoning:
            extra["reasoning"] = {"effort": self.reasoning}
        request: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "extra_body": extra,
        }
        if tools:
            request |= {"tools": tools, "tool_choice": tool_choice}
        return request

    async def _stream(self, request: dict[str, Any], on_text, started: float) -> Completion:
        """A streamed completion, put back together: its text, its tool calls (which arrive
        in pieces, by index) and its usage (in the last chunk)."""
        stream = await self.api.chat.completions.create(
            **request, stream=True, stream_options={"include_usage": True}
        )
        text: list[str] = []
        calls: dict[int, dict[str, str]] = {}
        usage, finish, first = None, None, None
        async for chunk in stream:
            usage = getattr(chunk, "usage", None) or usage
            if not chunk.choices:
                continue
            choice = chunk.choices[0]
            finish = choice.finish_reason or finish
            delta = choice.delta
            if delta.content:
                first = first if first is not None else time.monotonic() - started
                text.append(delta.content)
                await on_text(delta.content)
            for piece in delta.tool_calls or []:
                entry = calls.setdefault(piece.index, {"id": "", "name": "", "arguments": ""})
                entry["id"] = piece.id or entry["id"]
                if piece.function is not None:
                    entry["name"] += piece.function.name or ""
                    entry["arguments"] += piece.function.arguments or ""
        tool_calls = [
            SimpleNamespace(
                id=c["id"], function=SimpleNamespace(name=c["name"], arguments=c["arguments"])
            )
            for _, c in sorted(calls.items())
        ]
        message: dict[str, Any] = {"role": "assistant", "content": "".join(text) or None}
        if tool_calls:
            message["tool_calls"] = [
                {"id": c.id, "type": "function",
                 "function": {"name": c.function.name, "arguments": c.function.arguments}}
                for c in tool_calls
            ]  # fmt: skip
        return Completion(
            message=message,
            text="".join(text),
            tool_calls=tool_calls,
            model=request["model"],
            finish_reason=finish,
            input_tokens=getattr(usage, "prompt_tokens", 0) or 0,
            output_tokens=getattr(usage, "completion_tokens", 0) or 0,
            cost_usd=getattr(usage, "cost", 0) or 0,
            latency_s=0.0,
            first_token_s=first,
        )


def _completion(response: Any, model: str, latency: float, failed: list[str]) -> Completion:
    choice = response.choices[0]
    message = choice.message.model_dump(exclude_none=True)
    message.pop("refusal", None)
    message.pop("annotations", None)
    usage = response.usage
    return Completion(
        message=message,
        text=choice.message.content or "",
        tool_calls=list(choice.message.tool_calls or []),
        model=model,
        finish_reason=choice.finish_reason,
        input_tokens=getattr(usage, "prompt_tokens", 0) or 0,
        output_tokens=getattr(usage, "completion_tokens", 0) or 0,
        cost_usd=getattr(usage, "cost", 0) or 0,
        latency_s=latency,
        fallback_from=failed,
    )
