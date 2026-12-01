"""The job-postings database behind the MCP server (agent/mcp_server.py).

Rows: the 450 Djinni postings block 1 collected, 50 Python postings a year for 2019-2026
(data/archive/scraped/job/) and the 2025-2026 ones crawled live (data/scraped/job/), with
fields parsed from Djinni's facts: years of experience, English level, office or remote,
salary, cities. And DRAFTS: three made-up postings that recruiters have not published. They
belong to the "recruiters" group, which no other role may read: the server's access check is
tested on them.

The database is SQLite in memory, built from the committed JSON files when the server starts,
then switched to read-only (PRAGMA query_only). Callers pass filter values; the SQL is fixed
here, with parameters, and a role only ever sees the rows of its groups.
"""

import json
import re
import sqlite3
import statistics
import threading
from dataclasses import dataclass
from pathlib import Path

from agent.schemas import (
    FindPostingsArgs,
    FoundPostings,
    Posting,
    PostingStats,
    PostingStatsArgs,
    PostingSummary,
    StatsGroup,
)

ROOT = Path(__file__).resolve().parents[2]
SOURCES = (ROOT / "data" / "archive" / "scraped" / "job", ROOT / "data" / "scraped" / "job")
# What each role may read; the agent's MCP client is a "candidate".
ROLES: dict[str, tuple[str, ...]] = {
    "candidate": ("public",),
    "recruiter": ("public", "recruiters"),
}
CEFR_LEVELS = ("A1", "A2", "B1", "B2", "C1", "C2")
DRAFTS = [
    {
        "job_id": 990001,
        "title": "Senior Python Engineer (draft, not published)",
        "company": "Drafts of the recruiting team (synthetic)",
        "posted": None,
        "facts": ["Full Remote", "Only from 5 years of experience", "English C1 - Advanced"],
        "salary": "$6000-7500",
        "description": "Draft. Budget approved for one position; publish after the hiring "
        "manager's review. Salary band is internal until then.",
    },
    {
        "job_id": 990002,
        "title": "Python Team Lead (draft, not published)",
        "company": "Drafts of the recruiting team (synthetic)",
        "posted": None,
        "facts": ["Office/Remote of your choice", "Only from 7 years of experience"],
        "salary": "$7000-8500",
        "description": "Draft. Replacement for a lead who is leaving; do not publish yet.",
    },
    {
        "job_id": 990003,
        "title": "Junior Python Developer (draft, not published)",
        "company": "Drafts of the recruiting team (synthetic)",
        "posted": None,
        "facts": ["Office Work", "No experience", "English B1 - Intermediate"],
        "salary": "$800-1200",
        "description": "Draft for the spring internship programme.",
    },
]


class Forbidden(Exception):
    """The role may not read this row: the server answers 403."""


@dataclass(frozen=True)
class Parsed:
    experience_years: float | None
    english: str | None
    remote: str | None
    salary_min: int | None
    salary_max: int | None
    cities: list[str]


# --- parsing Djinni's facts -----------------------------------------------------------------

_EXPERIENCE = re.compile(r"experience|досвід|years or more|at least a year", re.I)
_NO_EXPERIENCE = re.compile(r"no experience|без досвіду", re.I)
_YEARS = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:years?|рок|рік)", re.I)
_ENGLISH = re.compile(r"english|англ|английск", re.I)
_LEVEL_NAMES = [  # longest first: "upper intermediate" before "intermediate"
    (re.compile(r"no english|без англ", re.I), None),
    (re.compile(r"proficien|native|носій|вільний", re.I), "C2"),
    (re.compile(r"advanced|fluent|просунутий", re.I), "C1"),
    (re.compile(r"upper[\s-]*intermediate|вище середнього", re.I), "B2"),
    (re.compile(r"pre[\s-]*intermediate", re.I), "A2"),
    (re.compile(r"intermediate|середній", re.I), "B1"),
    (re.compile(r"elementary|beginner|елементарний|початковий", re.I), "A2"),
]
_REMOTE = re.compile(r"^(?:full remote|remote|тільки віддалено|віддалено|віддалена робота)$", re.I)
_HYBRID = re.compile(
    r"office/remote|office or remote|hybrid|partly remote|офіс або віддалено|гібрид"
    r"|office, remote|офіс, віддалена|, remote|віддалена робота, ",
    re.I,
)
_OFFICE = re.compile(r"office work|тільки офіс|office attendance", re.I)
_RANGE = re.compile(r"\$\s?(\d[\d\s]*)\s*[-–]\s*\$?\s?(\d[\d\s]*)")
_UP_TO = re.compile(r"(?:to|до|up to)\s*\$\s?(\d[\d\s]*)", re.I)
CITIES = {
    "Kyiv": ("kyiv", "київ", "киев"),
    "Lviv": ("lviv", "львів", "львов"),
    "Kharkiv": ("kharkiv", "харків", "харьков"),
    "Dnipro": ("dnipro", "дніпро", "днепр"),
    "Odesa": ("odesa", "одеса", "одесса"),
}


def parse_facts(facts: list[str], languages: list[str], salary: str) -> Parsed:
    english = [line for line in [*languages, *facts] if _ENGLISH.search(line)]
    return Parsed(
        experience_years=_experience(facts),
        english=next((level for line in english if (level := _level(line))), None),
        remote=_remote(facts),
        **_salary([salary, *facts]),
        cities=[
            city
            for city, names in CITIES.items()
            if any(name in fact.lower() for fact in facts for name in names)
        ],
    )


def _experience(facts: list[str]) -> float | None:
    """The fewest years of experience the posting considers, 0 for "no experience"."""
    years = []
    for fact in facts:
        if _NO_EXPERIENCE.search(fact):
            years.append(0.0)
        elif _EXPERIENCE.search(fact):
            found = _YEARS.search(fact)
            years.append(float(found.group(1).replace(",", ".")) if found else 1.0)
    return min(years) if years else None


def _level(line: str) -> str | None:
    if code := re.search(r"\b([ABC][12])\b", line):
        return code.group(1)
    for pattern, level in _LEVEL_NAMES:
        if pattern.search(line):
            return level
    return None


def _remote(facts: list[str]) -> str | None:
    if any(_HYBRID.search(fact) for fact in facts):
        return "hybrid"
    if any(_REMOTE.match(fact.strip()) for fact in facts):
        return "remote"
    if any(_OFFICE.search(fact) for fact in facts):
        return "office"
    return None


def _salary(lines: list[str]) -> dict[str, int | None]:
    for line in lines:
        if found := _RANGE.search(line):
            low, high = (int(re.sub(r"\s", "", g)) for g in found.groups())
            return {"salary_min": low, "salary_max": high}
        if found := _UP_TO.search(line):
            return {"salary_min": None, "salary_max": int(re.sub(r"\s", "", found.group(1)))}
    return {"salary_min": None, "salary_max": None}


# --- the database -----------------------------------------------------------------------------


def _records(sources: tuple[Path, ...]) -> list[dict]:
    """Every posting once by job id; a later folder (the live crawl) wins."""
    by_id: dict[int, dict] = {}
    for folder in sources:
        for path in sorted(folder.glob("*.json")):
            record = json.loads(path.read_text("utf-8"))
            job_id = int(record.get("job_id") or record["doc_id"].rsplit("-", 1)[-1])
            by_id[job_id] = record | {"job_id": job_id, "visibility": "public"}
    for draft in DRAFTS:
        by_id[draft["job_id"]] = {"languages": [], "skills": [], "url": "", "year": None} | draft
        by_id[draft["job_id"]]["visibility"] = "recruiters"
    return list(by_id.values())


def _has_word(text: str | None, word: str | None) -> bool:
    if not word:
        return True
    pattern = rf"(?<![\w+#]){re.escape(word.lower())}(?![\w+#])"
    return bool(text and re.search(pattern, text))


class JobsDB:
    def __init__(self, sources: tuple[Path, ...] = SOURCES) -> None:
        self._db = sqlite3.connect(":memory:", check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.create_function("has_word", 2, _has_word, deterministic=True)
        self._db.execute(
            """CREATE TABLE postings (
                posting_id INTEGER PRIMARY KEY, title TEXT NOT NULL, company TEXT,
                posted TEXT, year INTEGER, experience_years REAL, english TEXT, remote TEXT,
                salary TEXT, salary_min INTEGER, salary_max INTEGER, skills TEXT, cities TEXT,
                search TEXT NOT NULL, description TEXT NOT NULL, url TEXT NOT NULL,
                visibility TEXT NOT NULL)"""
        )
        for r in _records(sources):
            facts = r.get("facts", [])
            parsed = parse_facts(facts, r.get("languages", []), r.get("salary", ""))
            salary = r.get("salary") or next((fact for fact in facts if "$" in fact), None)
            skills = [s for s in r.get("skills", []) if not re.match(r"^\d|months?$", s)]
            search = f"{r['title']}\n{' '.join(skills)}\n{r.get('description', '')}".lower()
            self._db.execute(
                "INSERT INTO postings VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    r["job_id"], r["title"], r.get("company") or None,
                    r.get("posted") or r.get("date"),
                    r.get("year"), parsed.experience_years, parsed.english, parsed.remote,
                    salary, parsed.salary_min, parsed.salary_max,
                    json.dumps(skills, ensure_ascii=False), json.dumps(parsed.cities),
                    search, r.get("description", ""), r.get("url", ""), r["visibility"],
                ),
            )  # fmt: skip
        self._db.commit()
        self._db.execute("PRAGMA query_only = ON")  # from here on, nothing can write
        # One query at a time. The MCP server runs tools in worker threads, and two threads
        # on this one connection, both inside the Python function has_word, deadlock: every
        # later call then hangs (found by the agent's evals; tests/test_agent.py).
        self._lock = threading.Lock()

    # Every query below adds the role's groups; none takes SQL from its caller.

    def find(self, args: FindPostingsArgs, role: str) -> FoundPostings:
        with self._lock:
            return self._find(args, role)

    def _find(self, args: FindPostingsArgs, role: str) -> FoundPostings:
        where, params = self._where(args, role)
        total = self._db.execute(f"SELECT count(*) FROM postings WHERE {where}", params)
        rows = self._db.execute(
            f"SELECT * FROM postings WHERE {where} "
            "ORDER BY coalesce(posted, '') DESC, posting_id DESC LIMIT ?",
            [*params, args.limit],
        )
        return FoundPostings(total=total.fetchone()[0], postings=[_summary(r) for r in rows])

    def stats(self, args: PostingStatsArgs, role: str) -> PostingStats:
        with self._lock:
            return self._stats(args, role)

    def _stats(self, args: PostingStatsArgs, role: str) -> PostingStats:
        column = {
            "year": "year",
            "english": "english",
            "experience": "CAST(experience_years AS INTEGER)",
            "remote": "remote",
        }[args.group_by]
        everything = FindPostingsArgs(year_from=args.year_from, year_to=args.year_to)
        base_where, base_params = self._where(everything, role)
        where, params = self._where(
            FindPostingsArgs(
                skill=args.skill, text=args.text, year_from=args.year_from, year_to=args.year_to
            ),
            role,
        )
        totals = {
            row[0]: row[1]
            for row in self._db.execute(
                f"SELECT {column}, count(*) FROM postings WHERE {base_where} GROUP BY 1",
                base_params,
            )
        }
        groups = []
        for group, of_all in sorted(totals.items(), key=lambda item: str(item[0])):
            rows = self._db.execute(
                f"SELECT salary_max FROM postings WHERE {where} AND {column} IS ?",
                [*params, group],
            ).fetchall()
            tops = [row[0] for row in rows if row[0]]
            groups.append(
                StatsGroup(
                    group="unknown" if group is None else str(group),
                    postings=len(rows),
                    of_all=of_all,
                    share=round(len(rows) / of_all, 3) if of_all else 0.0,
                    with_salary=len(tops),
                    salary_top_median_usd=statistics.median(tops) if tops else None,
                )
            )
        return PostingStats(group_by=args.group_by, groups=groups)

    def get(self, posting_id: int, role: str) -> Posting:
        with self._lock:
            return self._get(posting_id, role)

    def _get(self, posting_id: int, role: str) -> Posting:
        row = self._db.execute(
            "SELECT * FROM postings WHERE posting_id = ?", [posting_id]
        ).fetchone()
        if row is None:
            raise LookupError(f"there is no posting {posting_id}")
        if row["visibility"] not in ROLES[role]:
            raise Forbidden(
                f"403 forbidden: posting {posting_id} belongs to the '{row['visibility']}' "
                f"group, and the '{role}' role may not read it"
            )
        return Posting(
            **_summary(row).model_dump(),
            skills=json.loads(row["skills"]),
            cities=json.loads(row["cities"]),
            description=row["description"][:4000],
        )

    def _where(self, args: FindPostingsArgs, role: str) -> tuple[str, list]:
        groups = ROLES[role]
        clauses = [f"visibility IN ({','.join('?' * len(groups))})"]
        params: list = list(groups)
        if args.text:
            clauses.append("instr(search, ?) > 0")
            params.append(args.text.lower())
        if args.skill:
            clauses.append("has_word(search, ?)")
            params.append(args.skill)
        if args.company:
            clauses.append("instr(lower(company), ?) > 0")
            params.append(args.company.lower())
        if args.year_from:
            clauses.append("year >= ?")
            params.append(args.year_from)
        if args.year_to:
            clauses.append("year <= ?")
            params.append(args.year_to)
        if args.max_experience is not None:
            clauses.append("(experience_years IS NULL OR experience_years <= ?)")
            params.append(args.max_experience)
        if args.max_english:
            allowed = CEFR_LEVELS[: CEFR_LEVELS.index(args.max_english) + 1]
            clauses.append(f"(english IS NULL OR english IN ({','.join('?' * len(allowed))}))")
            params.extend(allowed)
        if args.remote:
            clauses.append("remote = ?")
            params.append(args.remote)
        return " AND ".join(clauses), params


def _summary(row: sqlite3.Row) -> PostingSummary:
    return PostingSummary(
        posting_id=row["posting_id"],
        title=row["title"],
        company=row["company"],
        posted=row["posted"],
        year=row["year"],
        experience_years=row["experience_years"],
        english=row["english"],
        remote=row["remote"],
        salary=row["salary"],
        url=row["url"],
    )
