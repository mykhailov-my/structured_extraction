"""What the service keeps between requests, in Redis: conversations and background jobs.

Jobs run in the API process (FastAPI's BackgroundTasks), with their state here. A restart loses
the running ones: on start-up `recover` marks every queued or running job "interrupted", so a
client polling GET /v1/jobs/{id} learns to resubmit instead of waiting forever. README.md,
"Background jobs", says why not a queue with a worker.
"""

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from agent.agent import Conversation


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Conversations:
    def __init__(self, redis, ttl_s: int) -> None:
        self.redis, self.ttl_s = redis, ttl_s

    @staticmethod
    def _name(user: str, conversation_id: str) -> str:
        return f"conv:{user}:{conversation_id}"

    async def load(self, user: str, conversation_id: str) -> Conversation | None:
        raw = await self.redis.get(self._name(user, conversation_id))
        return Conversation.from_json(json.loads(raw)) if raw else None

    async def save(self, conversation: Conversation) -> None:
        raw = json.dumps(conversation.to_json(), ensure_ascii=False)
        await self.redis.set(self._name(conversation.user_id, conversation.id), raw, ex=self.ttl_s)


class Jobs:
    def __init__(self, redis, ttl_s: int) -> None:
        self.redis, self.ttl_s = redis, ttl_s

    async def create(self, owner: str, questions: list[str]) -> dict[str, Any]:
        job = {
            "job_id": uuid.uuid4().hex[:16],
            "owner": owner,
            "status": "queued",
            "created_at": _now(),
            "started_at": None,
            "finished_at": None,
            "done": 0,
            "total": len(questions),
            "results": [],
            "error": None,
        }
        await self._put(job)
        return job

    async def get(self, job_id: str) -> dict[str, Any] | None:
        raw = await self.redis.get(f"job:{job_id}")
        return json.loads(raw) if raw else None

    async def update(self, job: dict[str, Any], **fields: Any) -> dict[str, Any]:
        job |= fields
        await self._put(job)
        return job

    async def recover(self) -> int:
        """Jobs that were queued or running when the process stopped: interrupted."""
        count = 0
        async for name in self.redis.scan_iter(match="job:*"):
            job = json.loads(await self.redis.get(name) or "null")
            if job and job["status"] in ("queued", "running"):
                await self.update(
                    job,
                    status="interrupted",
                    finished_at=_now(),
                    error="the server restarted while the job ran: submit it again",
                )
                count += 1
        return count

    async def counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        async for name in self.redis.scan_iter(match="job:*"):
            job = json.loads(await self.redis.get(name) or "null")
            if job:
                counts[job["status"]] = counts.get(job["status"], 0) + 1
        return counts

    async def _put(self, job: dict[str, Any]) -> None:
        await self.redis.set(
            f"job:{job['job_id']}", json.dumps(job, ensure_ascii=False), ex=self.ttl_s
        )
