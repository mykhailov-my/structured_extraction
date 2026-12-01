"""Putting the agent together: block 2's search, the MCP server, the model, memory.

`open_shared` starts what every agent in a process shares: the model's async client, the
corpus search (its index and cross-encoder load once), and one session with the MCP server,
started as a subprocess over stdio. `build_agent` makes an agent on top, with its own faults,
outbox, memory and traces: each eval task gets its own.
"""

import asyncio
import os
import sys
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

import openai
from mcp import Client
from mcp.client.stdio import StdioServerParameters

from agent import llm
from agent.agent import Agent
from agent.config import ROOT, STATE, AgentConfig
from agent.executor import Executor
from agent.faults import FaultInjector
from agent.memory import Feedback, LongTermMemory
from agent.tools import Corpus, Outbox, QueryEmbedder, Tool, descriptions, mcp_tools
from rag import config as rag_paths
from rag.cli import retriever
from rag.config import load as load_rag
from rag.corpus_files import documents as read_documents


@dataclass
class Shared:
    config: AgentConfig
    api: openai.AsyncOpenAI
    corpus: Corpus
    embedder: QueryEmbedder
    mcp_tools: list[Tool]
    document_shas: dict[str, str]
    text: dict[str, str]  # the local tools' descriptions


def mcp_server_params(role: str, descriptions: str) -> StdioServerParameters:
    """How the agent starts its MCP server: this Python, `-m agent.mcp_server`, the role in
    its environment (the model can't change it)."""
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "agent.mcp_server"],
        env={"JOBS_MCP_ROLE": role, "JOBS_MCP_DESCRIPTIONS": descriptions},
        cwd=str(ROOT),
    )


@asynccontextmanager
async def open_shared(
    config: AgentConfig, *, api: openai.AsyncOpenAI | None = None, mcp_server=None
) -> AsyncIterator[Shared]:
    """`mcp_server`: an MCPServer to talk to in process (tests); by default the subprocess."""
    rag_config = load_rag()
    if api is None:
        key = os.environ.get("OPENROUTER_API_KEY")
        if not key:
            raise RuntimeError("OPENROUTER_API_KEY is not set: add it to .env")
        api = llm.client(key)
    docs = read_documents()
    embedder = QueryEmbedder(api, rag_config.models.embeddings)
    corpus = Corpus(retriever(rag_config), docs, mode=rag_config.search.mode, embed=embedder)
    await asyncio.to_thread(corpus.retriever.warm_up)
    params = mcp_server_params(config.mcp.role, config.mcp.descriptions)
    async with Client(mcp_server or params) as session:
        yield Shared(
            config=config,
            api=api,
            corpus=corpus,
            embedder=embedder,
            mcp_tools=await mcp_tools(session),
            document_shas={doc.doc_id: doc.sha256 for doc in docs},
            text=descriptions(config.prompts.tools),
        )


@dataclass
class Built:
    agent: Agent
    outbox: Outbox
    memory: LongTermMemory
    feedback: Feedback


def build_agent(
    shared: Shared,
    *,
    state: Path = STATE,
    faults: FaultInjector | None = None,
    redact: Callable[[str], str] | None = None,
    unmask: Callable[[str, dict[str, str]], str] | None = None,
    save_traces: bool = True,
    candidates: Path = rag_paths.EVALS / "agent" / "feedback_tasks.jsonl",
) -> Built:
    """`candidates`: where a bad or corrected answer becomes a candidate eval task (the
    service keeps them with its state, not in the repository's evals/)."""
    config = shared.config
    faults = faults if faults is not None else FaultInjector.from_env()
    outbox = Outbox(state / "outbox.jsonl")
    tools = [*shared.corpus.tools(shared.text), *shared.mcp_tools, outbox.tool(shared.text)]
    executor = Executor(tools, limits=config.limits, retries=config.retries, faults=faults)
    model = llm.ChatModel(
        shared.api,
        [config.models.agent, config.models.fallback],
        reasoning=config.models.reasoning,
        faults=faults,
    )
    memory = LongTermMemory(state / "memory", config.memory, shared.document_shas)
    feedback = Feedback(state / "feedback.jsonl", candidates, memory)
    agent = Agent(
        config,
        model,
        tools,
        executor,
        memory,
        traces=state / "traces" if save_traces else None,
        redact=redact,
        unmask=unmask,
    )
    return Built(agent, outbox, memory, feedback)
