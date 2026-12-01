"""Injected tool failures, to check what the agent does when a tool misbehaves:

    FAULTS=timeout:search_corpus,503:find_postings@1,schema:posting_stats,drop:send_report

Each item is `kind[:tool][@times]`. No tool, or `*`, is every tool; `@n` fails only the first
n calls, so a retry can succeed. The kinds:

- timeout: the call takes longer than the tool's timeout (raised at once, not waited out);
- 503, 429: the service answers Service Unavailable, or Too Many Requests with Retry-After;
- schema: the service answers in a changed format, its result's main field renamed;
- drop: the call goes through, then the connection drops before its answer arrives.

The agent's executor (agent/executor.py) wraps every tool, local or MCP, in `FaultInjector`;
evals give each task its own faults, and the CLI reads FAULTS from the environment.
"""

import os
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

KINDS = ("timeout", "503", "429", "schema", "drop")


class ToolTimeout(Exception):
    pass


class ToolUnavailable(Exception):
    def __init__(self, status: int, message: str, retry_after: float | None = None) -> None:
        super().__init__(f"{status} {message}")
        self.status, self.retry_after = status, retry_after


class ConnectionDropped(Exception):
    """The call was made; whether it took effect is unknown to the caller."""


@dataclass(frozen=True)
class Fault:
    kind: str
    tool: str | None = None  # None: every tool
    times: int | None = None  # None: every call

    def matches(self, tool: str) -> bool:
        return self.tool in (None, tool)


def parse(spec: str | None) -> list[Fault]:
    faults = []
    for item in filter(None, (part.strip() for part in (spec or "").split(","))):
        item, _, times = item.partition("@")
        kind, _, tool = item.partition(":")
        if kind not in KINDS:
            raise ValueError(f"unknown fault {kind!r}: one of {', '.join(KINDS)}")
        faults.append(
            Fault(kind, None if tool in ("", "*") else tool, int(times) if times else None)
        )
    return faults


class FaultInjector:
    def __init__(self, faults: list[Fault] | None = None) -> None:
        self.faults = faults or []
        self._used: Counter[Fault] = Counter()

    @classmethod
    def from_env(cls) -> "FaultInjector":
        return cls(parse(os.environ.get("FAULTS")))

    def __bool__(self) -> bool:
        return bool(self.faults)

    async def call(self, tool: str, run: Callable[[], Awaitable[Any]]) -> Any:
        fault = next((f for f in self.faults if f.matches(tool) and self._left(f)), None)
        if fault is None:
            return await run()
        self._used[fault] += 1
        match fault.kind:
            case "timeout":
                raise ToolTimeout(f"{tool} did not answer in time (injected)")
            case "503":
                raise ToolUnavailable(503, "Service Unavailable (injected)")
            case "429":
                raise ToolUnavailable(429, "Too Many Requests (injected)", retry_after=1.0)
            case "schema":
                return renamed(await run())
            case "drop":
                await run()
                raise ConnectionDropped(f"{tool}: the connection dropped after the call (injected)")
        raise AssertionError(fault.kind)

    def _left(self, fault: Fault) -> bool:
        return fault.times is None or self._used[fault] < fault.times


def renamed(result: Any) -> Any:
    """The result as a changed API would send it: its first field under another name."""
    if not isinstance(result, dict) or not result:
        return {"data": result}
    first = next(iter(result))
    return {"data" if first != "data" else "items": result[first]} | {
        key: value for key, value in result.items() if key != first
    }
