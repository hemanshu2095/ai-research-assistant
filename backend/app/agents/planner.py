"""Planner: turns the topic into sub-questions that can be researched in parallel."""

from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.runtime import Runtime
from langgraph.types import Send

from ..config import DEPTHS
from ..schemas import Plan
from ..state import ResearchState
from ..textutil import count
from . import DATA_RULE, Context, emitter

INSTRUCTIONS = f"""You are the Planner in a research team. Break a topic into sub-questions that other \
agents will research on the web at the same time, without seeing each other's work.

- Each question must stand on its own: name the subject instead of writing "it" or "this".
- Together the questions must cover the topic without overlapping.
- Prefer questions with checkable answers: what happened, how much, who, when, how, with what effect.
- If the topic asks for the latest state of something, make the questions ask about recent months.
- If earlier research is given, build on it: ask what is new or missing. It may be out of date, so \
have the most important points checked again.

{DATA_RULE}"""


async def plan(state: ResearchState, runtime: Runtime[Context]) -> dict[str, Any]:
    emit = emitter(runtime, "planner")
    emit("start", "Breaking the topic into questions")
    limit = DEPTHS[state["depth"]].questions
    earlier = "\n".join(
        f'<earlier_research date="{m["created_at"]}">\nTopic: {m["topic"]}\n{m["summary"]}\n'
        + "\n".join(f"- {fact}" for fact in m["facts"])
        + "\n</earlier_research>"
        for m in state["memories"]
    )
    models = runtime.context.models
    result = await models.structured(
        models.fast,
        Plan,
        [
            SystemMessage(INSTRUCTIONS),
            HumanMessage(
                f"Today is {state['today']}.\nWrite at most {limit} questions.\n{earlier}\n"
                f"<topic>\n{state['topic']}\n</topic>"
            ),
        ],
    )
    tasks = [
        {"id": f"Q{i}", "question": q.question, "why": q.why}
        for i, q in enumerate(result.questions[:limit], 1)
    ]
    made = {"title": result.title, "sections": result.sections, "questions": tasks}
    await runtime.context.db.update_run(state["run_id"], title=result.title, plan=made)
    emit("done", f"Planned {count(len(tasks), 'question')}", tasks=tasks, title=result.title)
    return {"plan": made, "tasks": tasks, "round": 1, "revisions": 0}


def send_researchers(state: ResearchState) -> list[Send]:
    """Starts one Research Agent per open question. LangGraph runs them in parallel."""
    shared = {key: state[key] for key in ("run_id", "topic", "depth", "today")}
    return [Send("research", {**shared, "task": task}) for task in state["tasks"]]
