"""service.yaml, checked, and the secrets from the environment (.env)."""

import hashlib
import os
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

ROOT = Path(__file__).resolve().parents[2]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RateLimit(_Strict):
    requests: int = 20
    window_s: int = 60


class Budget(_Strict):
    usd: float = 0.5
    tokens: int = 1_000_000


class Cache(_Strict):
    ttl_s: int = 3600
    stale_ttl_s: int = 604_800


class Conversations(_Strict):
    ttl_s: int = 86_400


class Jobs(_Strict):
    max_questions: int = 20
    ttl_s: int = 86_400


class Guardrails(_Strict):
    max_question_chars: int = 2000
    block_injection: bool = True


class Degrade(_Strict):
    retry_after_s: int = 30


class Alerts(_Strict):
    window_s: int = 300
    failover_share: float = 0.2
    failover_min_calls: int = 5
    budget_share: float = 0.8
    dont_know_share: float = 0.5
    dont_know_min: int = 10


class Settings(_Strict):
    rate_limit: RateLimit = RateLimit()
    budget: Budget = Budget()
    cache: Cache = Cache()
    conversations: Conversations = Conversations()
    jobs: Jobs = Jobs()
    guardrails: Guardrails = Guardrails()
    degrade: Degrade = Degrade()
    alerts: Alerts = Alerts()


def load(path: Path = ROOT / "service.yaml") -> Settings:
    return Settings.model_validate(yaml.safe_load(path.read_text("utf-8")) or {})


def api_keys(spec: str | None = None) -> dict[str, str]:
    """SERVICE_API_KEYS, "key:user,key:user", as {sha256 of the key: user}: the keys
    themselves are never kept, logged or used as Redis keys."""
    spec = os.environ.get("SERVICE_API_KEYS", "") if spec is None else spec
    keys = {}
    for item in filter(None, (part.strip() for part in spec.split(","))):
        key, _, user = item.partition(":")
        keys[key_id(key)] = user or "user"
    return keys


def key_id(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()[:16]
