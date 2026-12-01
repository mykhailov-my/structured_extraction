"""agent.yaml, checked: the agent's models, prompt versions, limits, retries and memory."""

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

ROOT = Path(__file__).resolve().parents[2]
PROMPTS = ROOT / "prompts" / "agent"
EVALS = ROOT / "evals" / "agent"
STATE = ROOT / "data" / "agent"  # memory, outbox, traces: git-ignored


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Models(_Strict):
    agent: str
    fallback: str | None = None
    reasoning: str | None = None


class Prompts(_Strict):
    system: str
    tools: str


class Limits(_Strict):
    max_steps: int = 8
    max_tool_calls: int = 12
    max_tokens: int = 60_000
    max_usd: float = 0.02
    reserve_tokens: int = 6_000
    llm_timeout_s: float = 45
    tool_timeout_s: float = 20
    request_timeout_s: float = 120


class Retries(_Strict):
    attempts: int = 3
    backoff_s: float = 0.5
    max_backoff_s: float = 4


class Memory(_Strict):
    history_tokens: int = 2_500
    max_facts: int = 20
    preference_days: int = 180
    correction_days: int = 60


class Mcp(_Strict):
    role: str = "candidate"
    descriptions: str = "v2"  # prompts/mcp/jobs_<version>.yaml


class AgentConfig(_Strict):
    models: Models
    prompts: Prompts
    limits: Limits = Limits()
    retries: Retries = Retries()
    memory: Memory = Memory()
    mcp: Mcp = Mcp()
    thresholds: dict[str, float] = {}


def load(path: Path = ROOT / "agent.yaml") -> AgentConfig:
    return AgentConfig.model_validate(yaml.safe_load(path.read_text("utf-8")))
