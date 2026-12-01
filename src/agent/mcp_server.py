"""`jobs`: an MCP server over the job-postings database (agent/jobs_db.py), with three
read-only tools: find_postings, posting_stats and get_posting.

    python -m agent.mcp_server              # stdio: what the agent starts and talks to
    python -m agent.mcp_server --http 8765  # Streamable HTTP, for other MCP clients

What the server allows is decided here, not by its callers:
- read-only: the database is built in memory and then switched to PRAGMA query_only; no tool
  writes, runs SQL, a shell, or reads a file a caller names;
- arguments are validated against agent/schemas.py (lengths, characters, ranges, enums), and
  a bad call is answered with what was wrong;
- a role sees only its groups' rows. The role comes from the environment the server is
  started with (JOBS_MCP_ROLE, "candidate" by default), never from a tool's arguments, so
  the model can't raise its own rights. A row of another group is a 403, and the error says
  not to look for it another way.

The tools' descriptions are in prompts/mcp/jobs_<version>.yaml, versioned like the prompts;
agent.yaml's `mcp.descriptions` picks the version (JOBS_MCP_DESCRIPTIONS).
"""

import argparse
import inspect
import logging
import os
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

import yaml
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import BaseModel

from agent.jobs_db import ROLES, Forbidden, JobsDB
from agent.schemas import (
    FindPostingsArgs,
    FoundPostings,
    GetPostingArgs,
    Posting,
    PostingStats,
    PostingStatsArgs,
)

ROOT = Path(__file__).resolve().parents[2]
DESCRIPTIONS = "v2"  # the default; JOBS_MCP_DESCRIPTIONS chooses another
READ_ONLY = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=False)


def descriptions(version: str) -> dict[str, str]:
    if not version.startswith("v") or not version[1:].isdigit():
        raise SystemExit(f"bad descriptions version {version!r}")
    path = ROOT / "prompts" / "mcp" / f"jobs_{version}.yaml"
    return yaml.safe_load(path.read_text("utf-8"))["tools"]


def build_server(
    role: str | None = None, db: JobsDB | None = None, version: str | None = None
) -> MCPServer:
    role = role or os.environ.get("JOBS_MCP_ROLE", "candidate")
    version = version or os.environ.get("JOBS_MCP_DESCRIPTIONS", DESCRIPTIONS)
    if role not in ROLES:
        raise SystemExit(f"unknown role {role!r}: one of {', '.join(ROLES)}")
    db = db or JobsDB()
    text = descriptions(version)
    server = MCPServer(
        "jobs",
        instructions=f"Djinni job postings 2019-2026, read-only, as the '{role}' role.",
        version=version,
    )

    def find_postings(args: FindPostingsArgs) -> FoundPostings:
        return db.find(args, role)

    def posting_stats(args: PostingStatsArgs) -> PostingStats:
        return db.stats(args, role)

    def get_posting(args: GetPostingArgs) -> Posting:
        try:
            return db.get(args.posting_id, role)
        except Forbidden as e:
            raise ToolError(
                f"{e}. Tell the user you have no access to it; don't try to get it another way."
            ) from e
        except LookupError as e:
            raise ToolError(f"404 not found: {e}") from e

    for handler, model, result in (
        (find_postings, FindPostingsArgs, FoundPostings),
        (posting_stats, PostingStatsArgs, PostingStats),
        (get_posting, GetPostingArgs, Posting),
    ):
        server.add_tool(
            _flat(handler, model, result),
            name=handler.__name__,
            description=text[handler.__name__],
            annotations=READ_ONLY,
        )
    return server


def _flat(handler: Callable, model: type[BaseModel], result: type[BaseModel]) -> Callable:
    """The handler as a function of the model's fields, which is how the SDK reads a tool's
    arguments: one schema, agent/schemas.py, for the server and the agent."""
    parameters = [
        inspect.Parameter(
            name,
            inspect.Parameter.KEYWORD_ONLY,
            default=inspect.Parameter.empty if field.is_required() else field.default,
            annotation=Annotated[field.annotation, field],
        )
        for name, field in model.model_fields.items()
    ]

    def tool(**values):
        return handler(model(**values))

    tool.__name__ = handler.__name__
    tool.__signature__ = inspect.Signature(parameters, return_annotation=result)
    tool.__annotations__ = {p.name: p.annotation for p in parameters} | {"return": result}
    return tool


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m agent.mcp_server", description=__doc__)
    parser.add_argument("--http", type=int, metavar="PORT", help="serve Streamable HTTP")
    parser.add_argument("--role", choices=list(ROLES), help="default: JOBS_MCP_ROLE")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)
    logging.getLogger("mcp").setLevel(logging.WARNING)
    server = build_server(args.role)
    if args.http:
        server.run("streamable-http", host="127.0.0.1", port=args.http)
    else:
        server.run("stdio")


if __name__ == "__main__":
    main()
