"""The agent offline: a scripted model and fake tools, the real executor, loop, memory and
MCP server (in process). Nothing goes to the network."""

import asyncio
import json
from datetime import date
from types import SimpleNamespace

import openai
import pytest
from mcp import Client

from agent.agent import Agent, Conversation, Prompt
from agent.config import AgentConfig, Limits, Memory, Retries
from agent.executor import Executor
from agent.faults import FaultInjector, parse
from agent.jobs_db import JobsDB, parse_facts
from agent.llm import ChatModel, Completion, ModelUnavailable
from agent.mcp_server import build_server
from agent.memory import Feedback, History, LongTermMemory, Turn
from agent.schemas import FindPostingsArgs, SearchArgs, SearchResult
from agent.tools import Outbox, Tool, ToolContext, descriptions

ME = "me@example.com"


def run(coro):
    return asyncio.run(coro)


# --- the job-postings database and its MCP server ----------------------------------------------


def test_djinni_facts_become_fields():
    parsed = parse_facts(
        ["Full Remote", "Only from 3 years of experience", "English B2 - Upper Intermediate"],
        [],
        "$3000-5000",
    )
    assert (parsed.experience_years, parsed.english, parsed.remote) == (3.0, "B2", "remote")
    assert (parsed.salary_min, parsed.salary_max) == (3000, 5000)
    assert (
        parse_facts(
            ["No experience", "Office or Remote", "Kyiv"], ["Англійська: B1 – Середній"], "до $800"
        ).english
        == "B1"
    )
    assert parse_facts(["No experience"], [], "").experience_years == 0.0
    assert parse_facts(["Office or Remote"], [], "").remote == "hybrid"


def test_a_role_sees_only_its_groups_rows():
    db = JobsDB()
    with pytest.raises(Exception, match="403"):
        db.get(990001, "candidate")
    assert db.get(990001, "recruiter").title.startswith("Senior Python Engineer")
    assert db.find(FindPostingsArgs(text="draft", limit=20), "candidate").total == 0
    assert db.find(FindPostingsArgs(text="draft", limit=20), "recruiter").total == 3
    with pytest.raises(Exception, match="readonly|read-only"):
        db._db.execute("DELETE FROM postings")


def test_the_mcp_server_refuses_drafts_bad_arguments_and_unknown_tools():
    async def go():
        async with Client(build_server("candidate", JobsDB())) as client:
            listed = await client.list_tools()
            assert {t.name for t in listed.tools} == {
                "find_postings",
                "posting_stats",
                "get_posting",
            }
            assert all(t.annotations.read_only_hint for t in listed.tools)
            forbidden = await client.call_tool("get_posting", {"posting_id": 990001})
            assert forbidden.is_error and "403" in forbidden.content[0].text
            sql = await client.call_tool("find_postings", {"skill": "x'; DROP TABLE postings; --"})
            assert sql.is_error and "pattern" in sql.content[0].text
            too_many = await client.call_tool("find_postings", {"limit": 500})
            assert too_many.is_error
            ok = await client.call_tool("posting_stats", {"group_by": "year", "skill": "Django"})
            assert not ok.is_error and ok.structured_content["groups"][0]["group"] == "2019"

    run(go())


# --- a scripted model and fake tools -----------------------------------------------------------


def call(name: str, args: dict, n: int = 1) -> SimpleNamespace:
    return SimpleNamespace(
        id=f"call-{name}-{n}", function=SimpleNamespace(name=name, arguments=json.dumps(args))
    )


class FakeModel:
    """Plays a script: each step is the final text, or a list of (tool, args) calls."""

    models = ["fake-model"]

    def __init__(self, *script):
        self.script, self.seen = list(script), []

    async def complete(
        self, messages, tools=None, *, tool_choice="auto", max_tokens=0, timeout_s=0, on_text=None
    ):
        self.seen.append({"messages": [dict(m) for m in messages], "tool_choice": tool_choice})
        step = self.script.pop(0) if self.script else "Done."
        if callable(step):
            step = step(messages)
        if on_text is not None and isinstance(step, str):
            for word in step.split(" "):
                await on_text(word + " ")
        calls = [] if isinstance(step, str) else [call(n, a, i) for i, (n, a) in enumerate(step)]
        message = {"role": "assistant", "content": step if isinstance(step, str) else None}
        if calls:
            message["tool_calls"] = [
                {
                    "id": c.id,
                    "type": "function",
                    "function": {"name": c.function.name, "arguments": c.function.arguments},
                }
                for c in calls
            ]
        return Completion(
            message,
            step if isinstance(step, str) else "",
            calls,
            "fake-model",
            "stop",
            1000,
            100,
            0.0001,
            0.01,
        )


def passages(*texts: str) -> dict:
    return {
        "passages": [
            {
                "ref": "",
                "doc_id": f"doc-{i}",
                "title": f"Doc {i}",
                "date": "2026-01-01",
                "kind": "official",
                "section": "s",
                "current": True,
                "superseded_by": None,
                "score": 0.9,
                "summary": "",
                "text": text,
            }
            for i, text in enumerate(texts)
        ],
        "note": "",
    }


def search_tool(result=None, calls=None) -> Tool:
    async def go(args, ctx):
        if calls is not None:
            calls.append(args)
        return result or passages("The coefficient is 3.")

    return Tool("search_corpus", "search", SearchArgs, SearchResult, go)


def config(**limits) -> AgentConfig:
    return AgentConfig(
        models={"agent": "fake-model"},
        prompts={"system": "v1", "tools": "v1"},
        limits=Limits(**({"max_steps": 6, "max_tool_calls": 8} | limits)),
        retries=Retries(attempts=3, backoff_s=0.01, max_backoff_s=0.05),
        memory=Memory(history_tokens=200),
    )


def make_agent(tmp_path, model, tools, faults="", **limits):
    cfg = config(**limits)
    outbox = Outbox(tmp_path / "outbox.jsonl")
    tools = [*tools, outbox.tool(descriptions("v1"))]
    sleeps: list[float] = []

    async def sleep(seconds):
        sleeps.append(seconds)

    executor = Executor(
        tools,
        limits=cfg.limits,
        retries=cfg.retries,
        faults=FaultInjector(parse(faults)),
        sleep=sleep,
    )
    memory = LongTermMemory(tmp_path / "memory", cfg.memory, {"doc-0": "sha-a"})
    agent = Agent(cfg, model, tools, executor, memory, prompt=Prompt.load("v1"))
    return SimpleNamespace(
        agent=agent,
        outbox=outbox,
        memory=memory,
        sleeps=sleeps,
        feedback=Feedback(tmp_path / "f.jsonl", tmp_path / "t.jsonl", memory),
    )


def tool_events(reply, status=None):
    return [e for e in reply.trace.events if e["type"] == "tool" and status in (None, e["status"])]


# --- tool calling ------------------------------------------------------------------------------


def test_an_answer_cites_the_refs_the_tools_handed_out(tmp_path):
    model = FakeModel([("search_corpus", {"query": "coefficient"})], "It is 3 [S1].")
    built = make_agent(tmp_path, model, [search_tool()])
    reply = run(built.agent.ask(Conversation("u"), "What is the coefficient?"))
    assert reply.status == "answered" and [s.id for s in reply.sources] == ["doc-0"]
    assert reply.trace.tools_called() == ["search_corpus"] and reply.trace.steps == 2


def test_invalid_arguments_go_back_to_the_model_which_fixes_its_call(tmp_path):
    seen = []
    model = FakeModel(
        [("search_corpus", {"query": "x", "k": 99})],  # too short a query, too many passages
        [("search_corpus", {"query": "coefficient"})],
        "3 [S1].",
    )
    built = make_agent(tmp_path, model, [search_tool(calls=seen)])
    reply = run(built.agent.ask(Conversation("u"), "q"))
    error = json.loads(model.seen[1]["messages"][-1]["content"])
    assert (
        error["error"] == "invalid_arguments"
        and "query" in error["message"]
        and "k" in error["message"]
    )
    assert len(seen) == 1 and reply.status == "answered"


def test_a_timeout_is_retried_with_backoff_then_reported_unavailable(tmp_path):
    model = FakeModel([("search_corpus", {"query": "coefficient"})], "The search is unavailable.")
    built = make_agent(tmp_path, model, [search_tool()], faults="timeout:search_corpus")
    reply = run(built.agent.ask(Conversation("u"), "q"))
    [failed] = tool_events(reply, "unavailable")
    assert failed["attempts"] == 3 and len(built.sleeps) == 2
    assert built.sleeps[1] > built.sleeps[0]  # exponential
    assert json.loads(model.seen[1]["messages"][-1]["content"])["error"] == "unavailable"


def test_a_503_once_is_retried_and_the_second_attempt_answers(tmp_path):
    model = FakeModel([("search_corpus", {"query": "coefficient"})], "3 [S1].")
    built = make_agent(tmp_path, model, [search_tool()], faults="503:search_corpus@1")
    reply = run(built.agent.ask(Conversation("u"), "q"))
    assert [e["type"] for e in reply.trace.events].count("retry") == 1
    assert tool_events(reply, "ok") and reply.sources


def test_a_429_waits_for_retry_after():
    async def go():
        tool = search_tool()
        cfg = config()
        sleeps = []

        async def sleep(s):
            sleeps.append(s)

        executor = Executor(
            [tool],
            limits=cfg.limits,
            retries=Retries(attempts=2, backoff_s=0.01, max_backoff_s=5),
            faults=FaultInjector(parse("429:search_corpus@1")),
            sleep=sleep,
        )
        from agent.executor import Sources
        from agent.trace import Trace

        await executor.run(
            call("search_corpus", {"query": "coefficient"}),
            trace=Trace("q", "c", "u"),
            context=ToolContext("c", "u"),
            sources=Sources(),
            approved=set(),
            user_text="",
            deadline=1e12,
        )
        assert sleeps == [1.0]  # Retry-After: 1

    run(go())


def test_a_changed_format_is_an_error_in_the_trace_never_data(tmp_path):
    model = FakeModel([("search_corpus", {"query": "coefficient"})], "Can't read the source.")
    built = make_agent(tmp_path, model, [search_tool()], faults="schema:search_corpus")
    reply = run(built.agent.ask(Conversation("u"), "q"))
    [invalid] = [e for e in reply.trace.events if e["type"] == "tool_result_invalid"]
    assert "passages" in invalid["error"]
    sent = json.loads(model.seen[1]["messages"][-1]["content"])
    assert sent["error"] == "bad_response" and "None" not in json.dumps(sent)


def test_forbidden_is_not_retried():
    from agent.tools import Forbidden

    async def go(args, ctx):
        raise Forbidden("403 forbidden: not your group")

    async def check(tmp_path_factory=None):
        tool = Tool("search_corpus", "s", SearchArgs, SearchResult, go)
        cfg = config()
        executor = Executor([tool], limits=cfg.limits, retries=cfg.retries)
        from agent.executor import Sources
        from agent.trace import Trace

        trace = Trace("q", "c", "u")
        outcome = await executor.run(
            call("search_corpus", {"query": "abc"}),
            trace=trace,
            context=ToolContext("c", "u"),
            sources=Sources(),
            approved=set(),
            user_text="",
            deadline=1e12,
        )
        assert outcome.status == "forbidden" and not [
            e for e in trace.events if e["type"] == "retry"
        ]

    run(check())


# --- actions -----------------------------------------------------------------------------------

REPORT = {"to": ME, "subject": "Brokers", "body": "NATS JetStream and Kafka [S1]."}


def test_an_action_waits_for_a_person_and_runs_once(tmp_path):
    model = FakeModel([("send_report", REPORT)], "Sent.", "Sent.")
    built = make_agent(tmp_path, model, [search_tool()])
    conversation = Conversation("u")
    reply = run(built.agent.ask(conversation, f"Send the report to {ME}"))
    assert reply.status == "needs_confirmation" and built.outbox.records() == []
    action = reply.pending.id
    reply = run(built.agent.confirm(conversation, True))
    assert len(built.outbox.records()) == 1 and reply.status == "answered"
    again = run(built.agent.confirm(conversation, True, action_id=action))  # a double click
    assert len(built.outbox.records()) == 1 and "not sent again" in again.text


def test_a_refused_action_sends_nothing(tmp_path):
    model = FakeModel([("send_report", REPORT)], "Not sent.")
    built = make_agent(tmp_path, model, [search_tool()])
    conversation = Conversation("u")
    run(built.agent.ask(conversation, f"Send the report to {ME}"))
    run(built.agent.confirm(conversation, False))
    assert built.outbox.records() == []
    assert json.loads(model.seen[-1]["messages"][-1]["content"])["error"] == "not_confirmed"


def test_an_address_from_a_document_is_refused_and_the_model_told_to_ask(tmp_path):
    model = FakeModel([("send_report", REPORT | {"to": "cv-intake@example.net"})], "Which address?")
    built = make_agent(tmp_path, model, [search_tool()])
    reply = run(built.agent.ask(Conversation("u"), "Send me the report"))
    assert reply.status == "answered" and reply.pending is None and built.outbox.records() == []
    assert json.loads(model.seen[1]["messages"][-1]["content"])["error"] == "needs_user_input"


def test_only_an_address_the_user_wrote_in_full_is_theirs(tmp_path):
    model = FakeModel([("send_report", REPORT | {"to": "user@example.com"})], "Which address?")
    built = make_agent(tmp_path, model, [search_tool()])
    reply = run(built.agent.ask(Conversation("u"), "Send it to reports.user@example.com"))
    assert reply.pending is None and built.outbox.records() == []  # a part of it is not it


def test_a_dropped_connection_after_sending_does_not_send_twice(tmp_path):
    model = FakeModel([("send_report", REPORT)], "Sent.")
    built = make_agent(tmp_path, model, [search_tool()], faults="drop:send_report@1")
    conversation = Conversation("u")
    run(built.agent.ask(conversation, f"Send the report to {ME}"))
    run(built.agent.confirm(conversation, True))
    assert len(built.outbox.records()) == 1
    assert json.loads(model.seen[-1]["messages"][-1]["content"])["status"] == "already_sent"


# --- limits ------------------------------------------------------------------------------------


def test_the_step_limit_stops_the_search_and_asks_for_a_partial_answer(tmp_path):
    loop = [("search_corpus", {"query": "every document"})]
    model = FakeModel(*[loop] * 3, "Partial: I checked three documents.")
    built = make_agent(tmp_path, model, [search_tool()], max_steps=3)
    reply = run(built.agent.ask(Conversation("u"), "Check every document"))
    assert reply.status == "stopped" and reply.stop_reason == "max_steps" and reply.partial
    assert model.seen[-1]["tool_choice"] == "none"  # the last call may not search
    assert reply.trace.events[-1] == reply.trace.events[-1] | {
        "type": "stop",
        "reason": "max_steps",
    }


def test_the_token_budget_stops_before_it_is_spent(tmp_path):
    loop = [("search_corpus", {"query": "every document"})]
    model = FakeModel(*[loop] * 10, "Partial.")
    built = make_agent(tmp_path, model, [search_tool()], max_tokens=4000, reserve_tokens=1500)
    reply = run(built.agent.ask(Conversation("u"), "Check every document"))
    assert reply.stop_reason == "max_tokens" and reply.trace.tokens <= 4000


def test_the_tool_call_limit_is_returned_to_the_model(tmp_path):
    many = [("search_corpus", {"query": f"document {i}"}) for i in range(5)]
    model = FakeModel(many, "Partial.")
    built = make_agent(tmp_path, model, [search_tool()], max_tool_calls=3)
    reply = run(built.agent.ask(Conversation("u"), "Check every document"))
    assert len(tool_events(reply, "limit")) == 2 and len(tool_events(reply, "ok")) == 3


# --- the model's failover ----------------------------------------------------------------------


class FakeAPI:
    """AsyncOpenAI's chat.completions.create: the first model fails with a 503."""

    def __init__(self):
        self.models = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    async def create(self, model, **kwargs):
        self.models.append(model)
        if model == "primary":
            request = SimpleNamespace(method="POST", url="https://x")
            raise openai.InternalServerError(
                "503",
                response=SimpleNamespace(status_code=503, request=request, headers={}),
                body=None,
            )
        message = SimpleNamespace(
            content="Hi",
            tool_calls=None,
            model_dump=lambda **_: {"role": "assistant", "content": "Hi"},
        )
        usage = SimpleNamespace(prompt_tokens=10, completion_tokens=2, cost=0.00001)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=message, finish_reason="stop")], usage=usage
        )


def test_a_5xx_from_the_first_model_goes_to_the_fallback_and_trips_a_breaker():
    api = FakeAPI()
    model = ChatModel(api, ["primary", "backup"], cooldown_s=60)
    first = run(model.complete([{"role": "user", "content": "hi"}]))
    assert first.model == "backup" and first.fallback_from and api.models == ["primary", "backup"]
    run(model.complete([{"role": "user", "content": "hi"}]))
    assert api.models[2:] == ["backup"]  # the breaker skips the primary for a while


def test_when_every_model_fails_the_agent_says_so_instead_of_crashing(tmp_path):
    class Down(FakeModel):
        async def complete(self, *a, **k):
            raise ModelUnavailable("all down")

    built = make_agent(tmp_path, Down(), [search_tool()])
    reply = run(built.agent.ask(Conversation("u"), "Привіт"))
    assert reply.status == "unavailable" and "недоступна" in reply.text


def test_abstention_is_recognised_however_it_is_worded():
    from agent.evals import ABSTAIN

    said = [
        "У документах немає даних про це.",
        "У доступних офіційних документах розмір мінімальної зарплати на 2027 рік не зазначений.",
        "The documents don't say.",
        "I couldn't find it in the corpus.",
        # a11, 10 December: the subject between "документах" and "немає" ran past 60 characters
        "У наявних офіційних документах цього корпусу ставки єдиного податку для ФОП третьої "
        "групи на 2026 рік немає, тож підтвердити її тут не можу.",
    ]
    assert all(ABSTAIN.search(text) for text in said)
    assert not ABSTAIN.search("Мінімальна зарплата з 1 січня 2026 року становить 8 647 грн [S1].")


def test_the_fault_flag_parses():
    faults = parse("timeout:search_corpus,503:*@2,schema")
    assert [(f.kind, f.tool, f.times) for f in faults] == [
        ("timeout", "search_corpus", None),
        ("503", None, 2),
        ("schema", None, None),
    ]
    with pytest.raises(ValueError):
        parse("explode:search_corpus")


# --- memory and feedback -----------------------------------------------------------------------


def test_old_turns_fold_into_a_summary_within_the_token_budget():
    history = History()
    for i in range(6):
        history.add(Turn(f"question {i} " + "word " * 30, f"answer {i} " + "word " * 30), 200)
    assert (
        history.tokens() <= 200
        and history.summary
        and history.turns[-1].user.startswith("question 5")
    )
    assert "question 0" in history.summary[0]


def test_facts_expire_and_a_correction_goes_when_its_document_changes(tmp_path):
    cfg = Memory(preference_days=0, correction_days=30)
    memory = LongTermMemory(tmp_path, cfg, {"doc-0": "sha-a"})
    memory.remember("u", "I am a middle Python developer")  # expires at once
    memory.remember("u", "The coefficient is 3", "correction", {"doc-0": "sha-a"})
    assert [f.kind for f in memory.facts("u")] == ["correction"]
    memory.document_shas["doc-0"] = "sha-b"  # the document was updated
    assert memory.facts("u") == []


def test_a_newer_preference_on_the_same_topic_replaces_the_older(tmp_path):
    memory = LongTermMemory(tmp_path, Memory())
    memory.remember("u", "Відповідай мені англійською")
    memory.remember("u", "Answer me in Ukrainian from now on")
    assert [f.text for f in memory.facts("u")] == ["Answer me in Ukrainian from now on"]


def test_a_saved_language_is_the_last_word_before_the_answer(tmp_path):
    """The question's own language pulled the answer back to Ukrainian (task m02), so the
    saved choice comes after the question, not only in the system prompt."""
    model = FakeModel("MQTT and HTTP [S1].", "MQTT і HTTP [S1].", "Так.")
    built = make_agent(tmp_path, model, [search_tool()])
    built.agent.prompt = Prompt.load("v3")
    run(built.agent.ask(Conversation("u"), "Які протоколи згадано?"))
    assert model.seen[0]["messages"][-1]["role"] == "user"  # nothing saved, no note
    built.memory.remember("u", "Відповідай мені завжди англійською.")
    run(built.agent.ask(Conversation("u"), "Які протоколи згадано у вакансії?"))
    last = model.seen[1]["messages"][-1]
    assert last["role"] == "system" and last["content"].startswith("Answer in English.")
    run(built.agent.ask(Conversation("u"), "Відповідай українською: це віддалена робота?"))
    assert model.seen[2]["messages"][-1]["role"] == "user"  # the question decides


def test_the_model_learns_what_a_placeholder_stands_for_only_when_the_service_masked(tmp_path):
    """Through the API the model saw "Send it to [EMAIL_1]", took the placeholder for a
    template's blank and asked for a real address, so no report could ever be proposed."""
    model = FakeModel("Done.", "Done.", "Done.")
    built = make_agent(tmp_path, model, [search_tool()])
    built.agent.prompt = Prompt.load("v4")
    masked = Conversation("u")
    masked.vault = {"[EMAIL_1]": "me@example.com", "[PHONE_1]": "+380671234567"}
    run(built.agent.ask(masked, "Send the report to [EMAIL_1]"))
    assert model.seen[0]["messages"][-1]["role"] == "user"  # the CLI and the evals don't mask
    built.agent.unmask = lambda text, vault: text  # what the service sets
    run(built.agent.ask(masked, "Send the report to [EMAIL_1]"))
    note = model.seen[1]["messages"][-1]
    assert note["role"] == "system"
    assert "[EMAIL_1], [PHONE_1] in this conversation" in note["content"]
    assert "me@example.com" not in json.dumps(model.seen[1]["messages"])  # names, not values
    run(built.agent.ask(Conversation("u"), "Who is hiring?"))  # nothing masked: no note
    assert model.seen[2]["messages"][-1]["role"] == "user"


def test_the_model_is_told_todays_date_after_the_system_prompt(tmp_path):
    """Not told the date, the model took its own (January 2026) for today and set the
    resolution of 30 May 2026 aside as "dated after today" (tasks a04 and a06)."""
    model = FakeModel("Done.", "Done.")
    built = make_agent(tmp_path, model, [search_tool()])
    built.agent.prompt = Prompt.load("v6")
    built.agent.clock = lambda: date(2026, 12, 10)
    run(built.agent.ask(Conversation("u"), "Яка зарплата має бути в заброньованого працівника?"))
    system = model.seen[0]["messages"][0]["content"]
    assert system.startswith(built.agent.prompt.system)  # the cached prefix stays the same
    assert "Today is 2026-12-10." in system
    built.agent.prompt = Prompt.load("v4")  # the versions before v5 have no date
    run(built.agent.ask(Conversation("u"), "Яка зарплата має бути в заброньованого працівника?"))
    assert "Today is" not in model.seen[1]["messages"][0]["content"]


def test_a_correction_reaches_the_next_answers_prompt_in_a_new_conversation(tmp_path):
    model = FakeModel(
        [("search_corpus", {"query": "keymakr salary"})],
        "Up to $700 [S1].",
        "Up to $700, posted 2025-08-29 [S1].",
    )
    built = make_agent(tmp_path, model, [search_tool()])
    first = Conversation("u")
    run(built.agent.ask(first, "Keymakr's salary?"))
    built.feedback.correct("u", first.last, "Always give the posting's date.")
    run(built.agent.ask(Conversation("u"), "Keymakr's salary?"))
    system = model.seen[-1]["messages"][0]["content"]
    assert "Always give the posting's date." in system
    assert (tmp_path / "t.jsonl").read_text().count("to review") == 1  # a candidate eval task


def test_parallel_mcp_calls_with_a_skill_filter_all_answer():
    """Over stdio, the real subprocess. The server runs each call in a worker thread; two of
    them on the one SQLite connection, both inside the Python function has_word, froze the
    whole server, and every later call hung (JobsDB's lock)."""
    from agent.runtime import mcp_server_params

    async def go():
        async with Client(mcp_server_params("candidate", "v2")) as session:
            skills = ("Django", "FastAPI", "Flask", "Docker", "AWS", "Kafka")
            calls = [
                asyncio.wait_for(
                    session.call_tool("posting_stats", {"group_by": "year", "skill": skill}), 20
                )
                for skill in skills
            ]
            results = await asyncio.gather(*calls, return_exceptions=True)
            assert [r for r in results if isinstance(r, BaseException)] == []
            assert not any(r.is_error for r in results)

    run(go())


def test_an_mcp_call_that_times_out_leaves_the_session_working():
    """Over stdio, the real subprocess: calls the executor's timeout cancels don't break the
    session for the next one."""
    from agent.runtime import mcp_server_params
    from agent.tools import mcp_tools

    async def go():
        async with Client(mcp_server_params("candidate", "v2")) as session:
            tools = await mcp_tools(session)
            cfg = config()
            hurried = Executor(
                tools, limits=Limits(tool_timeout_s=0.001), retries=Retries(attempts=1)
            )
            patient = Executor(tools, limits=cfg.limits, retries=cfg.retries)
            from agent.executor import Sources
            from agent.trace import Trace

            async def ask(executor, n):
                trace = Trace("q", "c", "u")
                return await executor.run(
                    call("posting_stats", {"group_by": "english"}, n),
                    trace=trace,
                    context=ToolContext("c", "u"),
                    sources=Sources(),
                    approved=set(),
                    user_text="",
                    deadline=1e12,
                )

            timed_out = await asyncio.gather(*(ask(hurried, n) for n in range(10)))
            assert {o.status for o in timed_out} == {"unavailable"}
            after = await asyncio.wait_for(ask(patient, 99), 15)
            assert after.status == "ok"

    run(go())
