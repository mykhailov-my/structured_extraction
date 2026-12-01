"""Per-key limits in Redis: requests per window, and tokens and dollars per day.

The request counter is one key per window, `rl:<key id>:<window number>`. INCR and EXPIRE go in
one MULTI/EXEC transaction, so a counter never lives without its expiry (if the process died
between the two, a key without EXPIRE would block its owner forever). Over the limit: 429 with
Retry-After, the seconds until the window ends.

The budget is a hash per key and day, `budget:<key id>:<YYYY-MM-DD>` with `usd` and `tokens`,
also written in one transaction and kept two days. A request is refused (429) once either is
spent, until UTC midnight; the request that crosses the line is let through, as its cost is
only known after it ran.
"""

import math
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from service.settings import Budget, RateLimit


@dataclass
class Decision:
    allowed: bool
    remaining: float
    retry_after_s: int
    used_share: float = 0.0


class RateLimiter:
    def __init__(self, redis, config: RateLimit) -> None:
        self.redis, self.config = redis, config

    async def hit(self, key_id: str, now: float | None = None) -> Decision:
        now = time.time() if now is None else now
        window = int(now // self.config.window_s)
        name = f"rl:{key_id}:{window}"
        async with self.redis.pipeline(transaction=True) as pipe:
            pipe.incr(name)
            pipe.expire(name, self.config.window_s)
            count, _ = await pipe.execute()
        retry_after = max(1, math.ceil(self.config.window_s - now % self.config.window_s))
        allowed = count <= self.config.requests
        return Decision(
            allowed, max(0, self.config.requests - count), retry_after, count / self.config.requests
        )


class DailyBudget:
    def __init__(self, redis, config: Budget) -> None:
        self.redis, self.config = redis, config

    @staticmethod
    def _name(key_id: str, day: datetime) -> str:
        return f"budget:{key_id}:{day.date().isoformat()}"

    async def check(self, key_id: str) -> Decision:
        today = datetime.now(UTC)
        spent = await self.redis.hgetall(self._name(key_id, today))
        usd = float(spent.get(b"usd", spent.get("usd", 0)) or 0)
        tokens = int(float(spent.get(b"tokens", spent.get("tokens", 0)) or 0))
        share = max(usd / self.config.usd, tokens / self.config.tokens)
        midnight = (today + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        retry_after = max(1, math.ceil((midnight - today).total_seconds()))
        return Decision(share < 1, max(0.0, self.config.usd - usd), retry_after, share)

    async def spend(self, key_id: str, usd: float, tokens: int) -> None:
        name = self._name(key_id, datetime.now(UTC))
        async with self.redis.pipeline(transaction=True) as pipe:
            pipe.hincrbyfloat(name, "usd", usd)
            pipe.hincrby(name, "tokens", tokens)
            pipe.expire(name, 2 * 86_400)
            await pipe.execute()
