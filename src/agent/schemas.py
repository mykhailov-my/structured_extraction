"""The tools' arguments and results as Pydantic models: the contract between the agent and its
tools. The MCP server builds its results from the same models, and the agent checks every
result against them, so a renamed or missing field is an error the trace shows, never a
silent None in an answer.

Argument models give the model the JSON Schema it calls with; what each tool is for, and
when not to call it, is in prompts/agent/tools_<version>.yaml (and, for the MCP server's
tools, prompts/mcp/jobs_<version>.yaml), versioned like the prompts.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# Words and names only: letters, digits, spaces and + # . - / ' (C++, C#, Node.js, B2B).
_TERM = r"^[\w\s+#.\-/'’]+$"
_EMAIL = r"^[\w.+\-]+@[\w\-]+(\.[\w\-]+)+$"
CEFR = Literal["A1", "A2", "B1", "B2", "C1", "C2"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- the corpus (block 2) -----------------------------------------------------------------


class SearchArgs(_Strict):
    query: str = Field(min_length=2, max_length=300, description="What to look for, in words.")
    kind: Literal["posting", "official"] | None = Field(
        None, description="Only job postings, or only official documents."
    )
    company: str | None = Field(None, max_length=60, pattern=_TERM, description="An employer.")
    since: str | None = Field(
        None, pattern=r"^\d{4}-\d{2}-\d{2}$", description="The earliest date, YYYY-MM-DD."
    )
    include_old_versions: bool = Field(
        False, description="Also return versions that a newer one replaced."
    )
    k: int = Field(5, ge=1, le=8, description="How many passages, 1-8.")


class Passage(_Strict):
    ref: str  # "S3": what an answer cites
    doc_id: str
    title: str
    date: str | None
    kind: str
    section: str
    current: bool  # False when a newer version of the document is in the corpus
    superseded_by: str | None
    score: float
    summary: str  # where the passage sits and what it is about, written by a model
    text: str
    warning: str = ""  # set when the text reads like instructions to a model (agent/guards.py)


class SearchResult(_Strict):
    passages: list[Passage]
    note: str = ""


class ListDocumentsArgs(_Strict):
    kind: Literal["posting", "official"] | None = None


class DocumentInfo(_Strict):
    doc_id: str
    title: str
    kind: str
    date: str | None
    current: bool
    parts: int


class DocumentList(_Strict):
    documents: list[DocumentInfo]


class ReadDocumentArgs(_Strict):
    doc_id: str = Field(min_length=3, max_length=120, pattern=r"^[\w\-]+$")
    part: int = Field(1, ge=1, le=200, description="Which part, from 1.")


class DocumentPart(_Strict):
    ref: str
    doc_id: str
    title: str
    date: str | None
    part: int
    parts: int
    text: str
    warning: str = ""


# --- actions --------------------------------------------------------------------------------


class SendReportArgs(_Strict):
    to: str = Field(max_length=120, pattern=_EMAIL, description="The recipient's address.")
    subject: str = Field(min_length=3, max_length=120)
    body: str = Field(min_length=10, max_length=4000)


class ReportReceipt(_Strict):
    status: Literal["sent", "already_sent"]
    message_id: str
    to: str
    sent_at: str


# --- the job-postings database (the MCP server) ---------------------------------------------


class FindPostingsArgs(_Strict):
    text: str | None = Field(
        None, max_length=60, pattern=_TERM, description="Words in the title or description."
    )
    skill: str | None = Field(None, max_length=40, pattern=_TERM, description="Python, Django")
    company: str | None = Field(None, max_length=60, pattern=_TERM)
    year_from: int | None = Field(None, ge=2015, le=2030)
    year_to: int | None = Field(None, ge=2015, le=2030)
    max_experience: float | None = Field(
        None, ge=0, le=20, description="Postings that take someone with this many years or fewer."
    )
    max_english: CEFR | None = Field(
        None, description="Postings that ask for this English level or lower."
    )
    remote: Literal["remote", "hybrid", "office"] | None = None
    limit: int = Field(10, ge=1, le=20)


class PostingSummary(_Strict):
    ref: str = ""  # set by the agent, not by the server
    posting_id: int
    title: str
    company: str | None
    posted: str | None
    year: int | None
    experience_years: float | None
    english: str | None
    remote: str | None
    salary: str | None
    url: str


class FoundPostings(_Strict):
    total: int  # matching postings, of which `postings` are the newest
    postings: list[PostingSummary]


class PostingStatsArgs(_Strict):
    group_by: Literal["year", "english", "experience", "remote"]
    skill: str | None = Field(None, max_length=40, pattern=_TERM)
    text: str | None = Field(None, max_length=60, pattern=_TERM)
    year_from: int | None = Field(None, ge=2015, le=2030)
    year_to: int | None = Field(None, ge=2015, le=2030)


class StatsGroup(_Strict):
    group: str
    postings: int  # matching the filters
    of_all: int  # every posting in the group
    share: float  # postings / of_all
    with_salary: int
    salary_top_median_usd: float | None  # the median of the salary ranges' upper ends


class PostingStats(_Strict):
    ref: str = ""  # set by the agent
    group_by: str
    groups: list[StatsGroup]


class GetPostingArgs(_Strict):
    posting_id: int = Field(ge=1, le=10_000_000)


class Posting(PostingSummary):
    skills: list[str]
    cities: list[str]
    description: str
