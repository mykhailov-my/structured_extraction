"""A question's trace: every call to the model and to a tool, with its timing, tokens and cost,
every retry, refusal and confirmation, and why the agent stopped. One JSON object a question,
appended to data/agent/traces/<date>.jsonl (and kept with the eval results).

`redact` is applied to everything that goes in: the service (block 4) passes its PII masking
there, so a trace never holds personal data.
"""

import json
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PREVIEW_CHARS = 600  # of a tool's result or a model's text


def _same(value: str) -> str:
    return value


@dataclass
class Trace:
    question: str
    conversation_id: str
    user_id: str
    trace_id: str = field(default_factory=lambda: uuid.uuid4().hex[:16])
    started_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))
    events: list[dict[str, Any]] = field(default_factory=list)
    stop_reason: str | None = None
    steps: int = 0  # calls to the model
    tool_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_s: float = 0.0
    last_step_tokens: int = 0  # the last call's, to estimate the next one's
    last_step_cost: float = 0.0
    redact: Callable[[str], str] = field(default=_same, repr=False)
    _start: float = field(default_factory=time.monotonic, repr=False)

    def __post_init__(self) -> None:
        self.question = self.redact(self.question)

    def event(self, kind: str, **fields: Any) -> dict[str, Any]:
        entry = {"ms": round(1000 * (time.monotonic() - self._start)), "type": kind}
        entry |= {key: self._clean(value) for key, value in fields.items()}
        self.events.append(entry)
        return entry

    def count(self, input_tokens: int, output_tokens: int, cost_usd: float) -> None:
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens
        self.cost_usd += cost_usd

    @property
    def tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def stop(self, reason: str, **fields: Any) -> None:
        self.stop_reason = reason
        self.latency_s = round(time.monotonic() - self._start, 3)
        self.event("stop", reason=reason, **fields)

    def tools_called(self) -> list[str]:
        """Every tool the model called, in order, executed or not."""
        return [e["name"] for e in self.events if e["type"] == "tool_call"]

    def to_json(self) -> dict[str, Any]:
        data = asdict(self)
        for private in ("redact", "_start"):
            data.pop(private)
        data["cost_usd"] = round(self.cost_usd, 6)
        return data

    def save(self, folder: Path) -> Path:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{self.started_at[:10]}.jsonl"
        with path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(self.to_json(), ensure_ascii=False) + "\n")
        return path

    def _clean(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.redact(value)
        if isinstance(value, dict):
            return {k: self._clean(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self._clean(v) for v in value]
        return value


def preview(text: str, limit: int = PREVIEW_CHARS) -> str:
    return text if len(text) <= limit else f"{text[:limit]}… ({len(text)} chars)"
