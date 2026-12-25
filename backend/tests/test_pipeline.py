"""The whole graph, on demo data, including the loops and the failures it should survive."""

from uuid import uuid4

import httpx
import openai
import pytest
from langchain_core.messages import HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver

from app import demo
from app.agents import Context
from app.agents.research import compact
from app.errors import AgentOutputError, DeadEnd, explain, is_fatal, is_transient
from app.graph import build_graph
from app.llm import Models
from app.schemas import FactCheck, Plan


async def execute(context: Context, depth="standard", topic=demo.DEMO_TOPIC, graph=None):
    run_id = await context.db.create_run(topic, depth, True)
    events = []
    graph = graph or build_graph(InMemorySaver())
    config = {"configurable": {"thread_id": str(run_id)}}
    start = {"run_id": str(run_id), "topic": topic, "depth": depth, "today": "1 January 2026"}
    async for event in graph.astream(start, config, context=context, stream_mode="custom"):
        events.append(event)
    return (await graph.aget_state(config)).values, events, await context.db.get_run(run_id)


async def test_standard_run_uses_every_safeguard(context):
    state, events, run = await execute(context)

    # The invented quote is caught by code, and the broad claim is narrowed.
    office = next(c for c in state["claims"] if "97%" in c["text"])
    assert office["verdict"] == "unsupported" and not office["evidence"]
    narrowed = next(c for c in state["claims"] if c["verdict"] == "partly")
    assert narrowed["text"] == demo.NARROWED and narrowed["original"]

    # A gap in the first analysis starts a second research round.
    assert state["round"] == 2
    assert any(f["id"].startswith("R2Q1.") for f in state["findings"])
    assert "hidden instructions" in " ".join(c["text"] for c in state["claims"])

    # The reviewer sends the made-up number back, then approves the revision.
    reviews = [e for e in events if e["agent"] == "reviewer" and e["kind"] == "done"]
    assert [r["data"]["approved"] for r in reviews] == [False, True]
    assert "1,200" not in run["report"]
    assert run["review"]["revisions"] == 1

    # The saved report has numbered notes, and no claim ids are left in it.
    assert "[1](#note-1)" in run["report"] and "[C" not in run["report"]
    assert [n["n"] for n in run["notes"]] == list(range(1, len(run["notes"]) + 1))
    assert all(n["evidence"] for n in run["notes"])


async def test_quick_run_reports_the_gap_instead_of_researching_it(context):
    state, _, run = await execute(context, depth="quick")
    assert state["round"] == 1
    assert "What this report could not establish" in run["report"]
    assert demo.SECURITY_GAP in run["report"]


async def test_one_failed_researcher_does_not_stop_the_run(context):
    class PartlyBroken(demo.DemoSearch):
        async def search(self, query, recency):
            if "memory" in query:
                raise httpx.ConnectError("no route")
            return await super().search(query, recency)

    broken = Context(db=context.db, models=context.models, search=PartlyBroken())
    state, events, run = await execute(broken)
    assert state["problems"] and "memory" in state["problems"][0]["question"]
    assert any(e["kind"] == "warning" for e in events)
    assert run["report"]


async def test_no_evidence_ends_with_a_clear_message(context):
    class Empty(demo.DemoSearch):
        async def search(self, query, recency):
            return []

    with pytest.raises(DeadEnd, match="nothing to report on"):
        await execute(Context(db=context.db, models=context.models, search=Empty()))


async def test_run_resumes_from_the_last_checkpoint(context):
    """A crash in the writer must not repeat the research."""

    class Crashing(demo.DemoChatModel):
        def _generate(self, messages, **kwargs):
            if not kwargs.get("use_tools"):
                raise openai.AuthenticationError(
                    "bad key",
                    response=httpx.Response(401, request=httpx.Request("POST", "http://x")),
                    body=None,
                )
            return super()._generate(messages, **kwargs)

    saver = InMemorySaver()
    graph = build_graph(saver)
    run_id = await context.db.create_run(demo.DEMO_TOPIC, "quick", True)
    config = {"configurable": {"thread_id": str(run_id)}}
    start = {"run_id": str(run_id), "topic": demo.DEMO_TOPIC, "depth": "quick", "today": "today"}
    crashing = Context(db=context.db, models=Models(fast=Crashing(), smart=Crashing()), search=context.search)
    with pytest.raises(openai.AuthenticationError):
        await graph.ainvoke(start, config, context=crashing)
    assert (await graph.aget_state(config)).next == ("write",)

    events = [e async for e in graph.astream(None, config, context=context, stream_mode="custom")]
    assert {e["agent"] for e in events} == {"writer", "reviewer", "memory"}
    assert (await context.db.get_run(run_id))["report"]


async def test_fact_checker_that_skips_claims_leaves_them_unproven(context):
    class Lazy(demo.DemoChatModel):
        def with_structured_output(self, schema, **kwargs):
            normal = super().with_structured_output(schema, **kwargs)

            async def answer(messages):
                result = await normal.ainvoke(messages)
                if schema is FactCheck:
                    result["parsed"].checks = result["parsed"].checks[:1]
                return result

            return demo.RunnableLambda(answer)

    lazy = Context(
        db=context.db, models=Models(fast=context.models.fast, smart=Lazy()), search=context.search
    )
    state, _, _ = await execute(lazy, depth="quick")
    skipped = [c for c in state["claims"] if "no verdict" in c["reason"]]
    assert skipped and all(c["verdict"] == "unsupported" for c in skipped)


async def test_memory_recalls_related_topics_only(context):
    await execute(context, depth="quick")
    other = str(uuid4())
    assert await context.db.recall(other, "Latest developments in how AI agents use tools")
    assert not await context.db.recall(other, "Latest developments in ocean fishing quotas")
    assert not await context.db.recall(other, "Latest research trends")

    _, events, _ = await execute(context, depth="quick", topic="AI agents and memory tools")
    assert any("Remembered related research" in e["message"] for e in events)


async def test_structured_output_gets_one_repair_attempt():
    good = Plan(title="T", questions=[], sections=[])

    class Flaky(demo.DemoChatModel):
        replies: list = []

        def with_structured_output(self, schema, **kwargs):
            async def answer(messages):
                parsed = self.replies.pop(0)
                return {"raw": None, "parsed": parsed, "parsing_error": None if parsed else ValueError("bad")}

            return demo.RunnableLambda(answer)

    models = Models(fast=Flaky(replies=[None, good]), smart=Flaky(replies=[None, None]))
    assert await models.structured(models.fast, Plan, [HumanMessage("x")]) == good
    with pytest.raises(AgentOutputError):
        await models.structured(models.smart, Plan, [HumanMessage("x")])


def test_compact_shortens_only_older_tool_results():
    messages = [HumanMessage("q" * 900)] + [ToolMessage("x" * 900, tool_call_id=str(i)) for i in range(4)]
    sizes = [len(m.content) for m in compact(messages)]
    assert sizes[0] == 900 and sizes[-2:] == [900, 900] and all(s < 700 for s in sizes[1:3])
    assert len(messages[1].content) == 900  # the originals are untouched


def test_errors_are_sorted_correctly():
    def api_error(kind, status, message):
        return kind(
            message, response=httpx.Response(status, request=httpx.Request("POST", "http://x")), body=None
        )

    busy = api_error(openai.RateLimitError, 429, "slow down")
    broke = api_error(openai.RateLimitError, 429, "Error code: insufficient_quota")
    bad_key = api_error(openai.AuthenticationError, 401, "bad")
    assert is_transient(busy) and not is_fatal(busy)
    assert is_fatal(broke) and not is_transient(broke) and "credit" in explain(broke)
    assert is_fatal(bad_key) and "OPENAI_API_KEY" in explain(bad_key)
