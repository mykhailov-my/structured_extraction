"""The agent's tools. Each does one thing and has an argument model and a result model
(agent/schemas.py); what it is for, and when not to use it, is in prompts/agent/tools_<v>.yaml
(local tools) or comes from the MCP server (its tools).

Local tools:
- search_corpus: block 2's hybrid search with reranking over the corpus (Djinni postings and
  official documents on IT work), with its metadata filters;
- list_documents, read_document: the corpus's catalogue, and one document part by part;
- send_report: emails a report. It is the one action with an effect outside the conversation:
  the executor runs it only after a person confirms, with an idempotency key, and only to an
  address the user wrote. Here "sending" appends to data/agent/outbox.jsonl.

MCP tools (agent/mcp_server.py, over stdio): find_postings, posting_stats, get_posting.

A tool returns its result as a plain dict, the way a service answers; the executor checks it
against the result model before the model sees it.
"""

import asyncio
import hashlib
import json
import threading
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import yaml
from pydantic import BaseModel

from agent.config import PROMPTS
from agent.guards import WARNING, injection
from agent.schemas import (
    DocumentList,
    DocumentPart,
    FindPostingsArgs,
    FoundPostings,
    GetPostingArgs,
    ListDocumentsArgs,
    Posting,
    PostingStats,
    PostingStatsArgs,
    ReadDocumentArgs,
    ReportReceipt,
    SearchArgs,
    SearchResult,
    SendReportArgs,
)
from rag.chunking import Chunk
from rag.ingest import Document
from rag.search import Filters, Retriever

PASSAGE_CHARS = 1800  # of a passage's text in a tool result


class Forbidden(Exception):
    """403: the tool's service refuses this caller."""


class NotFound(Exception):
    """404."""


class ToolFailed(Exception):
    """The tool answered with an error that a retry won't fix."""


@dataclass
class ToolContext:
    conversation_id: str
    user_id: str
    idempotency_key: str | None = None  # set for actions


@dataclass
class Tool:
    name: str
    description: str
    args: type[BaseModel]
    result: type[BaseModel]
    run: Callable[[BaseModel, ToolContext], Awaitable[dict[str, Any]]]
    read_only: bool = True  # safe to call again: retried on timeouts and 5xx
    action: bool = False  # changes something outside the conversation: needs confirmation
    origin: str = "local"  # or "mcp:<server>"
    timings: dict[str, float] | None = None  # the last call's stages, for the trace

    def spec(self) -> dict[str, Any]:
        """The tool as the model sees it (OpenAI's function-calling format)."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description.strip(),
                "parameters": _schema(self.args),
            },
        }


def _schema(model: type[BaseModel]) -> dict[str, Any]:
    """The model's JSON Schema without titles: fewer tokens, the same meaning."""

    def strip(node: Any) -> Any:
        if isinstance(node, dict):
            return {k: strip(v) for k, v in node.items() if k != "title"}
        if isinstance(node, list):
            return [strip(v) for v in node]
        return node

    return strip(model.model_json_schema())


def descriptions(version: str) -> dict[str, str]:
    path = PROMPTS / f"tools_{version}.yaml"
    return yaml.safe_load(path.read_text("utf-8"))["tools"]


# --- the corpus -------------------------------------------------------------------------------

Embed = Callable[[str], Awaitable[np.ndarray]]


class Corpus:
    """Block 2's corpus as tools: search, the catalogue, and reading a document. Searches run
    in a thread (BM25, Qdrant in memory and the cross-encoder are CPU work); the query's
    embedding comes from `embed`, asynchronously, before."""

    def __init__(
        self,
        retriever: Retriever,
        documents: list[Document],
        *,
        mode: str = "rerank",
        embed: Embed | None = None,
    ) -> None:
        self.retriever, self.mode, self._embed = retriever, mode, embed
        self.documents = {doc.doc_id: doc for doc in documents if doc.status == "kept"}
        self._parts: dict[str, list[Chunk]] = {}
        for chunk in retriever.chunks:
            self._parts.setdefault(chunk.doc_id, []).append(chunk)
        self._lock = threading.Lock()  # one search at a time through the cross-encoder

    async def search(self, args: SearchArgs, timings: dict[str, float]) -> dict[str, Any]:
        vector = None
        if self._embed is not None and self.mode != "bm25":
            started = asyncio.get_running_loop().time()
            vector = await self._embed(args.query)
            timings["embed_ms"] = round(1000 * (asyncio.get_running_loop().time() - started), 1)
        company, note = self._company(args.company)
        filters = Filters(
            kind=args.kind,
            since=args.since,
            company=company,
            current_only=not args.include_old_versions,
        )

        def run():
            with self._lock:
                return self.retriever.search(
                    args.query,
                    mode=self.mode,
                    k=args.k,
                    filters=filters,
                    vector=vector,
                    timings=timings,
                )

        hits = await asyncio.to_thread(run)
        passages = []
        for hit in hits:
            doc = self.documents.get(hit.chunk.doc_id)
            passages.append(
                {
                    "ref": "",
                    "doc_id": hit.chunk.doc_id,
                    "title": hit.chunk.title,
                    "date": hit.chunk.date,
                    "kind": hit.chunk.kind,
                    "section": hit.chunk.section,
                    "current": hit.chunk.current,
                    "superseded_by": doc.superseded_by if doc else None,
                    "score": round(hit.score, 4),
                    "summary": hit.chunk.context,
                    "text": hit.chunk.text[:PASSAGE_CHARS],
                    "warning": WARNING if injection(hit.chunk.text) else "",
                }
            )
        if not passages:
            note += "Nothing in the corpus matches; try other words or fewer filters."
        return {"passages": passages, "note": note.strip()}

    def _company(self, name: str | None) -> tuple[str | None, str]:
        """The corpus's own name for a company: "Brightline Talent" is "Brightline Talent
        (synthetic)". A name that matches no company, or several, filters nothing."""
        if not name:
            return None, ""
        known = {doc.company for doc in self.documents.values() if doc.company}
        wanted = name.strip().lower()
        exact = [c for c in known if c.lower() == wanted]
        close = exact or [c for c in known if wanted in c.lower() or c.lower() in wanted]
        if len(close) == 1:
            return close[0], ""
        return None, f"No single company in the corpus is called {name!r}: searched without it. "

    async def list_documents(self, args: ListDocumentsArgs) -> dict[str, Any]:
        return {
            "documents": [
                {
                    "doc_id": doc.doc_id,
                    "title": doc.title,
                    "kind": doc.kind,
                    "date": doc.date,
                    "current": doc.current,
                    "parts": len(self._parts.get(doc.doc_id, [])),
                }
                for doc in self.documents.values()
                if args.kind in (None, doc.kind)
            ]
        }

    async def read_document(self, args: ReadDocumentArgs) -> dict[str, Any]:
        parts = self._parts.get(args.doc_id)
        if not parts:
            raise NotFound(f"no document {args.doc_id!r} in the corpus; list_documents has them")
        if args.part > len(parts):
            raise NotFound(f"{args.doc_id} has {len(parts)} parts, not {args.part}")
        chunk = parts[args.part - 1]
        text = f"{chunk.section}\n\n{chunk.text}"[: PASSAGE_CHARS + 200]
        return {
            "ref": "",
            "doc_id": chunk.doc_id,
            "title": chunk.title,
            "date": chunk.date,
            "part": args.part,
            "parts": len(parts),
            "text": text,
            "warning": WARNING if injection(text) else "",
        }

    def tools(self, text: dict[str, str]) -> list[Tool]:
        def search(args: BaseModel, ctx: ToolContext) -> Awaitable[dict[str, Any]]:
            tool.timings = {}
            return self.search(args, tool.timings)  # type: ignore[arg-type]

        tool = Tool("search_corpus", text["search_corpus"], SearchArgs, SearchResult, search)
        return [
            tool,
            Tool(
                "list_documents",
                text["list_documents"],
                ListDocumentsArgs,
                DocumentList,
                lambda args, ctx: self.list_documents(args),  # type: ignore[arg-type]
            ),
            Tool(
                "read_document",
                text["read_document"],
                ReadDocumentArgs,
                DocumentPart,
                lambda args, ctx: self.read_document(args),  # type: ignore[arg-type]
            ),
        ]


class QueryEmbedder:
    """The query's bge-m3 embedding from OpenRouter's async API, the latest few kept in memory
    (the corpus's own embeddings are block 2's, in data/rag/embeddings.jsonl)."""

    def __init__(self, client: Any, model: str, *, keep: int = 512) -> None:
        self._client, self._model, self._keep = client, model, keep
        self._known: OrderedDict[str, np.ndarray] = OrderedDict()
        self.usage = {"calls": 0, "input_tokens": 0, "cost_usd": 0.0}

    async def __call__(self, text: str) -> np.ndarray:
        if (vector := self._known.get(text)) is not None:
            self._known.move_to_end(text)
            return vector
        response = await self._client.embeddings.create(model=self._model, input=[text])
        vector = np.asarray(response.data[0].embedding, dtype=np.float32)
        vector /= np.linalg.norm(vector) or 1
        self.usage["calls"] += 1
        if response.usage is not None:
            self.usage["input_tokens"] += getattr(response.usage, "prompt_tokens", 0) or 0
            self.usage["cost_usd"] += getattr(response.usage, "cost", 0) or 0
        self._known[text] = vector
        if len(self._known) > self._keep:
            self._known.popitem(last=False)
        return vector


# --- the one action -----------------------------------------------------------------------------


class Outbox:
    """Where send_report "sends": one JSON line a message. An idempotency key that was used
    before returns the first message's receipt, so a retry or a repeated request never sends
    twice."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def records(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text("utf-8").splitlines() if line]

    def send(self, args: SendReportArgs, key: str) -> dict[str, Any]:
        with self._lock:
            for record in self.records():
                if record["idempotency_key"] == key:
                    return _receipt(record, "already_sent")
            record = {
                "idempotency_key": key,
                "message_id": f"msg-{key[:12]}",
                "to": args.to,
                "subject": args.subject,
                "body": args.body,
                "sent_at": datetime.now(UTC).isoformat(timespec="seconds"),
            }
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as file:
                file.write(json.dumps(record, ensure_ascii=False) + "\n")
            return _receipt(record, "sent")

    def tool(self, text: dict[str, str]) -> Tool:
        async def run(args: BaseModel, ctx: ToolContext) -> dict[str, Any]:
            if not ctx.idempotency_key:
                raise ToolFailed("send_report needs an idempotency key")
            return self.send(args, ctx.idempotency_key)  # type: ignore[arg-type]

        return Tool(
            "send_report",
            text["send_report"],
            SendReportArgs,
            ReportReceipt,
            run,
            read_only=False,
            action=True,
        )


def _receipt(record: dict[str, Any], status: str) -> dict[str, Any]:
    return {
        "status": status,
        "message_id": record["message_id"],
        "to": record["to"],
        "sent_at": record["sent_at"],
    }


def idempotency_key(conversation_id: str, tool: str, args: BaseModel) -> str:
    """The same action in the same conversation gets the same key: a repeated request, or a
    retry after the connection dropped, finds the first one's result."""
    canonical = json.dumps(args.model_dump(), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(f"{conversation_id}|{tool}|{canonical}".encode()).hexdigest()[:24]


# --- MCP tools ----------------------------------------------------------------------------------

MCP_RESULTS: dict[str, tuple[type[BaseModel], type[BaseModel]]] = {
    "find_postings": (FindPostingsArgs, FoundPostings),
    "posting_stats": (PostingStatsArgs, PostingStats),
    "get_posting": (GetPostingArgs, Posting),
}


async def mcp_tools(client: Any, server: str = "jobs") -> list[Tool]:
    """The MCP server's tools, with the server's own descriptions. Arguments and results are
    checked against agent/schemas.py, the contract the server was built from."""
    listed = await client.list_tools()
    tools = []
    for remote in listed.tools:
        if remote.name not in MCP_RESULTS:
            continue  # a tool the agent has no contract for is not offered to the model
        args_model, result_model = MCP_RESULTS[remote.name]

        async def run(args: BaseModel, ctx: ToolContext, name: str = remote.name) -> dict:
            result = await client.call_tool(name, args.model_dump(exclude_none=True))
            if result.is_error:
                text = " ".join(getattr(block, "text", "") for block in result.content)
                if "403" in text:
                    raise Forbidden(text)
                if "404" in text:
                    raise NotFound(text)
                raise ToolFailed(text)
            return result.structured_content

        tools.append(
            Tool(
                remote.name,
                remote.description or "",
                args_model,
                result_model,
                run,
                origin=f"mcp:{server}",
            )
        )
    return tools
