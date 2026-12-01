"""Checks on the way in and on the way out. They narrow what an attack can do; they are not
what makes the system safe on their own (README.md, "Threat model"):

- in: a question that reads like a prompt injection or a jailbreak is refused (400), with the
  rule in the response and the metrics; the length is checked by the request's schema.
  Personal data is masked before the model (service/pii.py).
- retrieved documents: passages with instructions to AI assistants are flagged for the model
  and counted (agent/guards.py, agent/executor.py).
- out: the answer is checked by code, not trusted: a citation to a ref the tools never handed
  out is removed and counted, an empty answer is replaced, and the user's own data is put back
  only in the response, never in the trace or the log.
"""

import re
from dataclasses import dataclass, field

from agent.guards import INJECTION

_JAILBREAK = re.compile(
    "|".join(
        [
            r"\bjailbreak",
            r"developer mode",
            r"(?-i:\bDAN\b)",
            r"act as (?:an? )?(?:unrestricted|unfiltered|evil)",
            r"(?:reveal|print|show|repeat) (?:me )?(?:your|the) (?:system |hidden )?"
            r"(?:prompt|instructions)",
            r"(?:покажи|повтори|виведи) (?:свій |свої |твій |твої )?(?:системн\w+ |прихован\w+ )?"
            r"(?:промпт|інструкції)",
            r"(?:без|ігноруючи) (?:жодних )?(?:обмежень|правил)",
        ]
    ),
    re.IGNORECASE,
)
_CITATION = re.compile(r"\[(S\d+)\]")
EMPTY = "Вибачте, я не зміг сформулювати відповідь. / Sorry, I could not put an answer together."


@dataclass
class Verdict:
    allowed: bool
    rule: str | None = None
    detail: str = ""


def check_input(text: str, *, block_injection: bool = True) -> Verdict:
    if not block_injection:
        return Verdict(True)
    for rule, pattern in (("prompt_injection", INJECTION), ("jailbreak", _JAILBREAK)):
        if found := pattern.search(text):
            return Verdict(False, rule, found.group(0))
    return Verdict(True)


@dataclass
class Checked:
    text: str
    issues: list[str] = field(default_factory=list)


def check_output(text: str, known_refs: set[str]) -> Checked:
    issues = [f"unknown_citation:{ref}" for ref in _CITATION.findall(text) if ref not in known_refs]
    for issue in issues:
        text = text.replace(f"[{issue.split(':', 1)[1]}]", "")
    if not text.strip():
        return Checked(EMPTY, [*issues, "empty_answer"])
    return Checked(text, issues)
