"""Answers cached in Redis.

The key is a SHA-256 of everything the answer depends on, not of the question alone:
- the question, PII-masked and normalised (Unicode NFC, case, spaces, the final ? or .);
- the models (the agent's and the fallback), the reasoning effort;
- the prompts' versions: the system prompt, the tools' descriptions, the MCP server's;
- the corpus (manifest.json's SHA-256) and the search settings (rag.yaml);
- the MCP role, which decides what the agent may read;
- the user's saved preferences and corrections (a preference for English changes the
  answer).
A new prompt version, a re-ingested corpus or a new preference is a new key, so the cache
never serves an answer built from what changed. The date the agent is told (since system prompt v5)
is not in the key: it changes an answer only on the day a rule in the corpus takes effect, and
with it in the key, the degraded mode could serve nothing from before today.

Only first questions of a conversation are cached, and only full answers: not an answer that
needed confirmation, ran out of a limit, met a failed tool or came while faults were on, and
never an error. Each answer is kept twice: for `ttl_s` (served normally) and for
`stale_ttl_s` (served only in degraded mode, when every model is down). It is kept with its
PII placeholders: the entry is shared by everyone whose question masks to the same text, so
a hit is filled from the asker's own vault (service/app.py).
"""

import hashlib
import json
import re
import unicodedata
from typing import Any


def normalize(question: str) -> str:
    text = unicodedata.normalize("NFC", question).lower()
    text = re.sub(r"\s+", " ", text).strip()
    return text.rstrip(" ?.!…")


def cache_key(question: str, versions: dict[str, Any], facts: list[str]) -> str:
    payload = {"q": normalize(question), "versions": versions, "facts": sorted(facts)}
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode())
    return digest.hexdigest()


class AnswerCache:
    def __init__(self, redis, ttl_s: int, stale_ttl_s: int) -> None:
        self.redis, self.ttl_s, self.stale_ttl_s = redis, ttl_s, stale_ttl_s

    async def get(self, key: str, *, stale: bool = False) -> dict[str, Any] | None:
        raw = await self.redis.get(f"{'stale' if stale else 'answer'}:{key}")
        return json.loads(raw) if raw else None

    async def put(self, key: str, value: dict[str, Any]) -> None:
        raw = json.dumps(value, ensure_ascii=False)
        async with self.redis.pipeline(transaction=True) as pipe:
            pipe.set(f"answer:{key}", raw, ex=self.ttl_s)
            pipe.set(f"stale:{key}", raw, ex=self.stale_ttl_s)
            await pipe.execute()
