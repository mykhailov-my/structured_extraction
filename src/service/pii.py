"""Personal data, found and masked before the model sees it and before anything is logged or
traced.

Libraries such as Presidio know emails and cards but not Ukrainian identifiers, so these rules
are our own:
- EMAIL;
- PHONE: Ukrainian numbers in any common writing (+380 67 123 45 67, 067-123-45-67,
  (067) 123 4567, 380671234567), and other international numbers with a + and 10-14 digits;
- IPN: the РНОКПП (individual tax number), 10 digits whose last is the checksum of the first
  nine; or 10 digits right after "ІПН", "РНОКПП", "ідентифікаційний код";
- PASSPORT: the old booklet (two Cyrillic capitals and six digits, "КВ 123456"), or nine
  digits after "паспорт" or "ID-картка";
- IBAN: UA and 27 digits;
- CARD: 13-19 digits that pass the Luhn check;
- NAME: only in a self-introduction ("мене звати Олена Петренко", "my name is ...").

`mask` replaces each with a numbered placeholder, [EMAIL_1], and returns the vault to undo it:
the model works with [EMAIL_1], and the executor puts the address back only into the action
it confirmed (agent/executor.py). `redact` masks without a vault, for logs and traces.
Names in free text are not found: a known gap, noted in README.md.
"""

import re
from dataclasses import dataclass, field

_EMAIL = re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+")
_PHONE = re.compile(r"(?<![\w+(])(?:\(?\+?\d[\d\s().\-]{8,18}\d)(?![\w])")
_TEN_DIGITS = re.compile(r"(?<!\d)\d{10}(?!\d)")
_IPN_WORD = re.compile(
    r"(?i)(?:іпн|рнокпп|ідентифікаційн\w* (?:код|номер)|податков\w* номер|tax (?:id|number))"
    r"\D{0,12}(\d{10})(?!\d)"
)
_PASSPORT_OLD = re.compile(r"(?<![А-ЯІЇЄҐA-Z])[А-ЯІЇЄҐ]{2}\s?\d{6}(?!\d)")
_PASSPORT_ID = re.compile(r"(?i)(?:паспорт\w*|id[\s-]?картк\w*|id card)\D{0,15}(\d{9})(?!\d)")
_IBAN = re.compile(r"(?i)\bUA\d{2}(?:\s?\d){25}\b")
_CARD = re.compile(r"(?<!\d)(?:\d[ \-]?){12,18}\d(?!\d)")
_NAME = re.compile(
    r"(?i:мене звати|меня зовут|my name is|я\s*[-—–]\s*)\s+"
    r"([A-ZА-ЯІЇЄҐ][\w'’\-]+(?:\s+[A-ZА-ЯІЇЄҐ][\w'’\-]+)?)"
)
_PLACEHOLDER = re.compile(r"\[(?:EMAIL|PHONE|IPN|PASSPORT|IBAN|CARD|NAME)_\d+\]")


def ipn_valid(digits: str) -> bool:
    """The РНОКПП's checksum: weights -1 5 7 9 4 6 10 5 7, sum mod 11 mod 10."""
    if len(digits) != 10 or not digits.isdigit():
        return False
    weights = (-1, 5, 7, 9, 4, 6, 10, 5, 7)
    total = sum(int(d) * w for d, w in zip(digits, weights, strict=False))
    return total % 11 % 10 == int(digits[9])


def luhn_valid(digits: str) -> bool:
    total = 0
    for i, d in enumerate(reversed(digits)):
        n = int(d) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def _phone(text: str) -> bool:
    digits = re.sub(r"\D", "", text)
    if len(digits) == 12 and digits.startswith("380"):
        return True
    if len(digits) == 10 and digits.startswith("0") and digits[1] in "3456789":
        return True
    return text.lstrip().startswith("+") and 10 <= len(digits) <= 14


@dataclass
class Masked:
    text: str
    vault: dict[str, str] = field(default_factory=dict)  # placeholder -> original
    found: dict[str, int] = field(default_factory=dict)  # kind -> how many


def mask(text: str, vault: dict[str, str] | None = None) -> Masked:
    """Every piece of personal data in `text` as a placeholder. A vault passed in is extended,
    and a value already in it keeps its placeholder, so a conversation's [EMAIL_1] stays the
    same address from turn to turn."""
    vault = dict(vault or {})
    known = {value: key for key, value in vault.items()}
    found: dict[str, int] = {}
    spans: list[tuple[int, int, str]] = []

    def take(kind: str, start: int, end: int) -> None:
        if any(s < end and start < e for s, e, _ in spans):
            return  # overlaps something already found
        spans.append((start, end, kind))

    for m in _EMAIL.finditer(text):
        take("EMAIL", *m.span())
    for m in _IBAN.finditer(text):
        take("IBAN", *m.span())
    for m in _IPN_WORD.finditer(text):
        take("IPN", *m.span(1))
    for m in _TEN_DIGITS.finditer(text):
        if ipn_valid(m.group()) and not _phone(m.group()):
            take("IPN", *m.span())
    for m in _PASSPORT_ID.finditer(text):
        take("PASSPORT", *m.span(1))
    for m in _PASSPORT_OLD.finditer(text):
        take("PASSPORT", *m.span())
    for m in _CARD.finditer(text):
        digits = re.sub(r"\D", "", m.group())
        if 13 <= len(digits) <= 19 and luhn_valid(digits) and not _phone(m.group()):
            take("CARD", *m.span())
    for m in _PHONE.finditer(text):
        if _phone(m.group()):
            take("PHONE", *m.span())
    for m in _NAME.finditer(text):
        take("NAME", *m.span(1))

    out, last = [], 0
    for start, end, kind in sorted(spans):
        value = text[start:end]
        placeholder = known.get(value)
        if placeholder is None:
            n = 1 + sum(1 for key in vault if key.startswith(f"[{kind}_"))
            placeholder = f"[{kind}_{n}]"
            vault[placeholder], known[value] = value, placeholder
        out += [text[last:start], placeholder]
        found[kind] = found.get(kind, 0) + 1
        last = end
    out.append(text[last:])
    return Masked("".join(out), vault, found)


def unmask(text: str, vault: dict[str, str]) -> str:
    return _PLACEHOLDER.sub(lambda m: vault.get(m.group(), m.group()), text)


def redact(text: str) -> str:
    """Masked, for a log line or a trace: nothing to undo."""
    return mask(text).text
