"""What the agent remembers, and what it does with feedback.

Short-term, `History`: a conversation's turns, the user's question and the agent's answer
(not the tool calls, which are in the trace). The newest turns that fit in
`memory.history_tokens` go to the model word for word; older ones are folded into a summary,
a line a turn (the question and the start of the answer), kept to the last 12 lines.

Long-term, `LongTermMemory`: facts about a user across conversations, one JSON file a user in
data/agent/memory/. Only the user's own words become facts, through `/remember` or a
correction (`/fix`), never what a model or a document wrote, so a document can't plant
instructions in memory. A fact goes:
- when it expires: preferences after `preference_days`, corrections after `correction_days`;
- at once, for a correction, when a document it was about changes (its SHA-256 in the corpus
  differs from the one saved with the correction);
- when a newer fact on the same topic replaces it (the answer's language, for now);
- when the user has more than `max_facts`: the oldest first;
- or when the user says `/forget`.

Feedback, `Feedback`: `/good` and `/bad [why]` rate the last answer, `/fix <correction>`
corrects it. Every rating is logged with its trace id (data/agent/feedback.jsonl); a bad or
corrected answer also becomes a candidate task for the eval set
(evals/agent/feedback_tasks.jsonl, to review before it joins tasks.jsonl), and a correction
is saved as a fact, which the next answers read.
"""

import json
import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from agent.config import Memory
from rag.chunking import count_tokens

SUMMARY_LINES = 12
_LANGUAGE = re.compile(
    r"(answer|reply|respond|write|speak|відповідай|пиши|говори|відповіді).{0,40}"
    r"(english|ukrainian|англійськ|українськ)",
    re.IGNORECASE,
)


def now() -> datetime:
    return datetime.now(UTC)


# --- short-term --------------------------------------------------------------------------------


@dataclass
class Turn:
    user: str
    assistant: str
    sources: list[str] = field(default_factory=list)  # doc_ids and posting ids it cited


@dataclass
class History:
    turns: list[Turn] = field(default_factory=list)
    summary: list[str] = field(default_factory=list)

    def add(self, turn: Turn, limit_tokens: int) -> int:
        """Keep the turn; fold the oldest turns into the summary while the rest exceeds
        `limit_tokens`. Returns how many were folded."""
        self.turns.append(turn)
        folded = 0
        while len(self.turns) > 1 and self.tokens() > limit_tokens:
            old = self.turns.pop(0)
            cited = f" [{', '.join(old.sources)}]" if old.sources else ""
            self.summary.append(
                f"- Asked: «{_clip(old.user, 160)}»; answered: «{_clip(old.assistant, 220)}»{cited}"
            )
            folded += 1
        self.summary = self.summary[-SUMMARY_LINES:]
        return folded

    def tokens(self) -> int:
        return sum(count_tokens(t.user) + count_tokens(t.assistant) for t in self.turns)

    def messages(self) -> list[dict[str, str]]:
        out: list[dict[str, str]] = []
        for turn in self.turns:
            out += [
                {"role": "user", "content": turn.user},
                {"role": "assistant", "content": turn.assistant},
            ]
        return out

    def user_text(self) -> str:
        return "\n".join(turn.user for turn in self.turns)


def _clip(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


# --- long-term ---------------------------------------------------------------------------------


@dataclass
class Fact:
    id: str
    kind: str  # "preference" or "correction"
    text: str
    created_at: str
    expires_at: str
    topic: str | None = None  # facts on one topic replace each other
    documents: dict[str, str] = field(default_factory=dict)  # doc_id -> its SHA-256 then


class LongTermMemory:
    def __init__(
        self, folder: Path, config: Memory, document_shas: dict[str, str] | None = None
    ) -> None:
        self.folder, self.config = folder, config
        self.document_shas = document_shas or {}

    def facts(self, user_id: str) -> list[Fact]:
        """The user's live facts; expired and stale ones are deleted on the way."""
        stored = self._read(user_id)
        live = [fact for fact in stored if not self._stale(fact)]
        if len(live) != len(stored):
            self._write(user_id, live)
        return live

    def remember(
        self,
        user_id: str,
        text: str,
        kind: str = "preference",
        documents: dict[str, str] | None = None,
    ) -> Fact:
        days = self.config.correction_days if kind == "correction" else self.config.preference_days
        topic = "language" if _LANGUAGE.search(text) else None
        fact = Fact(
            id=uuid.uuid4().hex[:8],
            kind=kind,
            text=" ".join(text.split())[:500],
            created_at=now().isoformat(timespec="seconds"),
            expires_at=(now() + timedelta(days=days)).isoformat(timespec="seconds"),
            topic=topic,
            documents=documents or {},
        )
        facts = [
            f
            for f in self.facts(user_id)
            if not (topic and f.topic == topic) and f.text.lower() != fact.text.lower()
        ]
        facts.append(fact)
        self._write(user_id, facts[-self.config.max_facts :])
        return fact

    def forget(self, user_id: str, what: str = "all") -> int:
        facts = self.facts(user_id)
        kept = [] if what == "all" else [f for f in facts if f.id != what]
        self._write(user_id, kept)
        return len(facts) - len(kept)

    def prompt(self, user_id: str) -> str:
        facts = self.facts(user_id)
        if not facts:
            return ""
        lines = [f"- ({fact.kind}, {fact.created_at[:10]}) {fact.text}" for fact in facts]
        return (
            "What this user told you in earlier conversations, in their own words. Follow it "
            "unless their current message asks for something else in so many words (the "
            "language a question is written in is not such a request):\n" + "\n".join(lines)
        )

    def language(self, user_id: str, question: str = "") -> str | None:
        """The language the user's newest fact on it asks answers in. None if there is no
        such fact, or if the question itself names a language (then the question decides)."""
        if _LANGUAGE.search(question):
            return None
        for fact in reversed(self.facts(user_id)):
            if fact.topic == "language" and (found := _LANGUAGE.search(fact.text)):
                ukrainian = found.group(2).lower().startswith(("ukr", "укр"))
                return "Ukrainian" if ukrainian else "English"
        return None

    def _stale(self, fact: Fact) -> bool:
        if datetime.fromisoformat(fact.expires_at) <= now():
            return True
        return any(
            self.document_shas.get(doc_id, sha) != sha for doc_id, sha in fact.documents.items()
        )

    def _path(self, user_id: str) -> Path:
        safe = re.sub(r"[^\w\-]", "_", user_id)[:64]
        return self.folder / f"{safe}.json"

    def _read(self, user_id: str) -> list[Fact]:
        path = self._path(user_id)
        if not path.exists():
            return []
        return [Fact(**row) for row in json.loads(path.read_text("utf-8"))]

    def _write(self, user_id: str, facts: list[Fact]) -> None:
        path = self._path(user_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        rows = [asdict(fact) for fact in facts]
        path.write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


# --- feedback ----------------------------------------------------------------------------------


class Feedback:
    def __init__(self, log: Path, candidates: Path, memory: LongTermMemory) -> None:
        self.log, self.candidates, self.memory = log, candidates, memory

    def rate(self, user_id: str, last: dict[str, Any], good: bool, note: str = "") -> None:
        self._append(
            self.log,
            {"rating": "good" if good else "bad", "note": note, **last, "user_id": user_id},
        )
        if not good:
            self._candidate(last, note=note)

    def correct(self, user_id: str, last: dict[str, Any], correction: str) -> Fact:
        """Save the correction as a fact, tied to the documents the answer cited, and as a
        candidate task."""
        documents = {
            doc_id: self.memory.document_shas[doc_id]
            for doc_id in last.get("documents", [])
            if doc_id in self.memory.document_shas
        }
        about = _clip(last.get("question", ""), 120)
        text = f"Correction to your answer to «{about}»: {correction}" if about else correction
        fact = self.memory.remember(user_id, text, "correction", documents)
        self._append(
            self.log, {"rating": "corrected", "note": correction, **last, "user_id": user_id}
        )
        self._candidate(last, correction=correction)
        return fact

    def _candidate(self, last: dict[str, Any], **what: str) -> None:
        self._append(
            self.candidates,
            {
                "status": "to review",
                "trace_id": last.get("trace_id"),
                "question": last.get("question"),
                "answer": last.get("answer"),
                **what,
            },
        )

    @staticmethod
    def _append(path: Path, row: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        row = {"at": now().isoformat(timespec="seconds"), **row}
        with path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(row, ensure_ascii=False) + "\n")
