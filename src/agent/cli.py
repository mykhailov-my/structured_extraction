"""`python main.py agent <command>`: the agent's commands.

agent chat                 talk to it (`make agent`); /help lists the commands
agent ask "question"       one question, with its sources and trace
agent eval [--runs 3]      the task set (evals/agent/tasks.jsonl), checked (`make agent-eval`)
agent mcp [--http PORT]    the MCP server alone, for another MCP client
agent memory [--forget]    what the agent remembers about a user
"""

import argparse
import asyncio
import json
import logging
import sys

from agent.agent import Conversation, Reply
from agent.config import STATE, load
from agent.memory import LongTermMemory
from agent.runtime import build_agent, open_shared

log = logging.getLogger(__name__)
YES = {"y", "yes", "так", "т", "да", "ok"}
HELP = """Commands:
  /good, /bad [why]     rate the last answer (a bad one becomes a candidate eval task)
  /fix <correction>     correct the last answer: remembered and used from now on
  /remember <fact>      something about you to keep between conversations
  /memory, /forget [id] what is remembered; forget one fact or everything
  /new                  a new conversation (long-term memory stays)
  /quit"""


def main(argv: list[str]) -> int:
    args = _parser().parse_args(argv)
    if args.command is None:
        args = _parser().parse_args(["chat"])
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    logging.getLogger().setLevel(logging.WARNING)  # main.py's INFO prints every HTTP request
    return args.handler(args)


def _ask(args: argparse.Namespace) -> int:
    async def run() -> int:
        async with open_shared(load()) as shared:
            built = build_agent(shared)
            conversation = Conversation(args.user)
            reply = await built.agent.ask(conversation, args.question)
            while reply.pending is not None:
                _show(reply)
                approve = args.yes or (not args.no and _confirm())
                reply = await built.agent.confirm(conversation, approve)
            _show(reply, verbose=True)
            return 0

    return asyncio.run(run())


def _chat(args: argparse.Namespace) -> int:
    async def run() -> int:
        async with open_shared(load()) as shared:
            built = build_agent(shared)
            conversation = Conversation(args.user)
            print(f"Agent ready (user {args.user}). /help lists the commands.")
            while True:
                try:
                    text = input("\n> ").strip()
                except (EOFError, KeyboardInterrupt):
                    return 0
                if not text:
                    continue
                if text.startswith("/"):
                    if text in ("/quit", "/exit"):
                        return 0
                    if text == "/new":
                        conversation = Conversation(args.user)
                        print("A new conversation.")
                        continue
                    print(_command(text, built, conversation))
                    continue
                if conversation.paused is not None and text.lower() in YES | {"n", "no", "ні"}:
                    reply = await built.agent.confirm(conversation, text.lower() in YES)
                else:
                    reply = await built.agent.ask(conversation, text)
                _show(reply)

    return asyncio.run(run())


def _command(text: str, built, conversation: Conversation) -> str:
    name, _, rest = text.partition(" ")
    rest = rest.strip()
    last, user = conversation.last, conversation.user_id
    if name == "/help":
        return HELP
    if name == "/remember" and rest:
        fact = built.memory.remember(user, rest)
        return f"Remembered ({fact.id}): {fact.text}"
    if name == "/memory":
        facts = built.memory.facts(user)
        return (
            "\n".join(f"{f.id} {f.kind} until {f.expires_at[:10]}: {f.text}" for f in facts)
            or "Nothing."
        )
    if name == "/forget":
        return f"Forgot {built.memory.forget(user, rest or 'all')} fact(s)."
    if not last:
        return "There is no answer to rate yet."
    if name in ("/good", "/bad"):
        built.feedback.rate(user, last, name == "/good", rest)
        return "Thanks." if name == "/good" else "Noted: it is now a candidate eval task."
    if name == "/fix" and rest:
        fact = built.feedback.correct(user, last, rest)
        return f"Corrected; the next answers will use it ({fact.id})."
    return HELP


def _show(reply: Reply, *, verbose: bool = False) -> None:
    print(f"\n{reply.text}")
    if reply.sources:
        print("\nSources:")
        for source in reply.sources:
            where = f" {source.url}" if source.url else ""
            print(f"  [{source.ref}] {source.id} · {source.title} · {source.date or '-'}{where}")
    trace = reply.trace
    if verbose or reply.status != "answered":
        tools = ", ".join(trace.tools_called()) or "none"
        print(
            f"\n({reply.stop_reason}; {trace.steps} model calls, tools: {tools}; "
            f"{trace.tokens} tokens, ${trace.cost_usd:.4f}, {trace.latency_s:.1f} s; "
            f"trace {trace.trace_id})"
        )


def _confirm() -> bool:
    try:
        return input("Confirm? [y/N] ").strip().lower() in YES
    except EOFError:
        return False


def _mcp(args: argparse.Namespace) -> int:
    from agent.mcp_server import main as serve

    sys.argv = ["agent.mcp_server", *(["--http", str(args.http)] if args.http else [])]
    serve()
    return 0


def _memory(args: argparse.Namespace) -> int:
    config = load()
    memory = LongTermMemory(STATE / "memory", config.memory)
    if args.forget:
        print(f"Forgot {memory.forget(args.user)} fact(s).")
    else:
        print(
            json.dumps([f.__dict__ for f in memory.facts(args.user)], ensure_ascii=False, indent=1)
        )
    return 0


def _eval(args: argparse.Namespace) -> int:
    from agent.evals import run_evals

    return asyncio.run(
        run_evals(load(), runs=args.runs, only=args.only, concurrency=args.concurrency)
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python main.py agent",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    commands = parser.add_subparsers(dest="command", metavar="command")
    chat = commands.add_parser("chat", help="talk to the agent")
    chat.add_argument("--user", default="local")
    chat.set_defaults(handler=_chat)
    ask = commands.add_parser("ask", help="one question")
    ask.add_argument("question")
    ask.add_argument("--user", default="local")
    ask.add_argument("--yes", action="store_true", help="confirm actions without asking")
    ask.add_argument("--no", action="store_true", help="refuse actions without asking")
    ask.set_defaults(handler=_ask)
    evaluate = commands.add_parser("eval", help="run the task set and check it")
    evaluate.add_argument("--runs", type=int, default=3)
    evaluate.add_argument("--only", nargs="*", help="task ids")
    evaluate.add_argument("--concurrency", type=int, default=4)
    evaluate.set_defaults(handler=_eval)
    mcp = commands.add_parser("mcp", help="run the MCP server (stdio, or --http PORT)")
    mcp.add_argument("--http", type=int)
    mcp.set_defaults(handler=_mcp)
    memory = commands.add_parser("memory", help="show or clear a user's long-term memory")
    memory.add_argument("--user", default="local")
    memory.add_argument("--forget", action="store_true")
    memory.set_defaults(handler=_memory)
    return parser
