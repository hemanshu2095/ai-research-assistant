"""Long-term memory: recall earlier research at the start of a run, and save this one at the end."""

from typing import Any

from langgraph.runtime import Runtime

from .. import report
from ..state import ResearchState
from . import Context, emitter


async def recall(state: ResearchState, runtime: Runtime[Context]) -> dict[str, Any]:
    emit = emitter(runtime, "memory")
    memories = await runtime.context.db.recall(state["run_id"], state["topic"])
    if memories:
        topics = "; ".join(m["topic"] for m in memories)
        emit("info", f"Remembered related research: {topics}", memories=[m["topic"] for m in memories])
    return {"memories": memories}


async def finish(state: ResearchState, runtime: Runtime[Context]) -> dict[str, Any]:
    db = runtime.context.db
    body, notes = report.finalise(state["draft"], state["claims"])
    await db.update_run(state["run_id"], report=body, notes=notes)

    facts = [c["text"] for c in report.usable(state["claims"]) if c["importance"] != "low"][:12]
    summary = report.section(state["draft"], "Summary") or state["analysis"]["summary"]
    await db.remember(state["run_id"], state["topic"], summary, facts)
    emitter(runtime, "memory")("info", "Saved this research to memory for later topics")
    return {}
