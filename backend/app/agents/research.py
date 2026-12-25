"""Research Agent: answers one sub-question by calling web tools in a loop, then notes what it found."""

import asyncio
from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.runtime import Runtime

from ..config import DEPTHS
from ..errors import explain, is_fatal
from ..schemas import FindingSet
from ..state import ResearchTaskState
from ..textutil import best_passages, count, domain
from ..tools import Toolbox
from . import DATA_RULE, Context, emitter

TIME_LIMIT = 300  # seconds for one question
MAX_FINDINGS = 8

INVESTIGATE = f"""You are a Research Agent. Find reliable evidence that answers one question.

Search first, then read the pages most likely to hold the answer. Prefer primary sources, official \
documents, research papers and established news outlets over blogs and marketing pages. If a search \
returns nothing useful, change the words. When you have enough evidence, reply with the word DONE.

{DATA_RULE}"""

EXTRACT = f"""You are a Research Agent writing up your notes. From the sources, list the findings that \
help answer the question.

- One fact per finding. Keep names, numbers and dates exact.
- The quote must be copied word for word from the source you name. It is checked by a program, and a \
finding whose quote is not in the source is thrown away.
- Say only what the sources say. Do not add anything you already know.
- Give at most {MAX_FINDINGS} findings, the most useful first. If nothing helps, return none.

{DATA_RULE}"""


async def research(state: ResearchTaskState, runtime: Runtime[Context]) -> dict[str, Any]:
    task = state["task"]
    emit = emitter(runtime, "research", task=task["id"])
    emit("start", task["question"], question=task["question"])
    try:
        async with asyncio.timeout(TIME_LIMIT):
            findings = await _investigate(state, runtime.context, emit)
    except Exception as exc:
        if is_fatal(exc):
            raise
        # One failed researcher must not sink the others. The gap is reported instead.
        reason = explain(exc)
        emit("error", f"Gave up on this question: {reason}")
        return {"problems": [{"question": task["question"], "reason": reason}]}
    if not findings:
        emit("done", "Found no usable evidence", findings=0)
        return {"problems": [{"question": task["question"], "reason": "No usable evidence found."}]}
    emit("done", f"Noted {count(len(findings), 'finding')}", findings=len(findings))
    return {"findings": findings}


async def _investigate(state: ResearchTaskState, context: Context, emit) -> list[dict[str, Any]]:
    task, limits = state["task"], DEPTHS[state["depth"]]
    toolbox = Toolbox(
        run_id=state["run_id"], question=task["question"], limits=limits,
        db=context.db, search=context.search, emit=emit,
    )  # fmt: skip
    model = context.models.fast.bind_tools(list(toolbox.tools.values()))
    messages: list[BaseMessage] = [
        SystemMessage(INVESTIGATE),
        HumanMessage(
            f"Today is {state['today']}. You may search {limits.searches} times and read "
            f"{limits.reads} pages.\n<topic>{state['topic']}</topic>\n"
            f"<question>{task['question']}</question>"
        ),
    ]
    # The model chooses tools until it stops asking or runs out of turns.
    for _ in range(limits.searches + limits.reads + 1):
        reply = await model.ainvoke(compact(messages))
        messages.append(reply)
        if not reply.tool_calls:
            break
        messages += await asyncio.gather(*(toolbox.run(call) for call in reply.tool_calls))

    if not toolbox.seen:
        return []
    return await _write_up(state, context, toolbox)


def compact(messages: list[BaseMessage], keep: int = 2, limit: int = 600) -> list[BaseMessage]:
    """Short-term memory: shortens all but the newest tool results before each model call.

    Page text is already saved in PostgreSQL, so the model only needs a reminder of older results.
    """
    tool_positions = [i for i, m in enumerate(messages) if isinstance(m, ToolMessage)]
    old = set(tool_positions[:-keep])
    return [
        m.model_copy(update={"content": f"{m.content[:limit]}\n[shortened]"})
        if i in old and len(m.content) > limit
        else m
        for i, m in enumerate(messages)
    ]


async def _write_up(state: ResearchTaskState, context: Context, toolbox: Toolbox) -> list[dict[str, Any]]:
    task = state["task"]
    sources = await context.db.get_sources(state["run_id"], sorted(toolbox.seen))
    blocks = [
        f'<source number="{n}" site="{domain(s["url"])}" date="{s["published"] or "unknown"}">\n'
        f"{s['title']}\n{best_passages(s['content'] or s['snippet'], task['question'], 5_000)}\n</source>"
        for n, s in sources.items()
    ]
    result = await context.models.structured(
        context.models.fast,
        FindingSet,
        [
            SystemMessage(EXTRACT),
            HumanMessage("\n".join(blocks) + f"\n<question>{task['question']}</question>"),
        ],
    )
    kept = [f for f in result.findings if f.source in sources][:MAX_FINDINGS]
    return [{"id": f"{task['id']}.{i}", **f.model_dump()} for i, f in enumerate(kept, 1)]
