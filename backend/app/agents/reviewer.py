"""Reviewer Agent: judges the draft, and decides whether it goes back to the writer."""

from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.runtime import Runtime

from .. import report
from ..config import DEPTHS
from ..schemas import Review
from ..state import ResearchState
from . import DATA_RULE, Context, emitter

INSTRUCTIONS = f"""You are the Reviewer in a research team, and the last check before a reader sees the \
report. Compare the draft with the topic, the planned questions and the checked claims.

Score coverage, accuracy, clarity and structure from 1 to 5. Then list the issues, worst first, five at \
most, each with a concrete fix.

Use must_fix only for problems that would mislead the reader or leave the topic unanswered: a statement \
that goes beyond its cited claims, a key claim left out, a contradiction, a missing answer. Wording and \
style are minor. If the draft is good, return no issues; do not invent any.

{DATA_RULE}"""

# Problems found by code, with the fix the writer is told to make.
_AUDIT_FIXES = {
    "unknown_citations": ("must_fix", "Cites claims that do not exist: {}", "Cite a real claim or remove the statement."),
    "unexplained_numbers": ("must_fix", "Has numbers that are not in the cited claims: {}", "Correct or remove them."),
    "uncited": ("minor", "Has statements without a citation: {}", "Cite the claims they rest on, or remove them."),
    "missing_key_claims": ("minor", "Leaves out key claims: {}", "Work them in where they fit."),
}  # fmt: skip


async def review(state: ResearchState, runtime: Runtime[Context]) -> dict[str, Any]:
    emit = emitter(runtime, "reviewer")
    emit("start", "Reviewing the draft")
    audit = report.audit(state["draft"], state["claims"], state["topic"])
    claims = "\n".join(
        f'<claim id="{c["id"]}" importance="{c["importance"]}">{c["text"]}</claim>'
        for c in report.usable(state["claims"])
    )
    questions = "\n".join(f"- {q['question']}" for q in state["plan"]["questions"])
    models = runtime.context.models
    result = await models.structured(
        models.smart,
        Review,
        [
            SystemMessage(INSTRUCTIONS),
            HumanMessage(
                f"<topic>{state['topic']}</topic>\n<questions>\n{questions}\n</questions>\n{claims}\n"
                f"<draft>\n{state['draft']}\n</draft>"
            ),
        ],
    )
    # The program's findings go first: they are certain, while the model's are opinions.
    issues = [
        {"severity": severity, "problem": problem.format("; ".join(audit[name][:5])), "fix": fix}
        for name, (severity, problem, fix) in _AUDIT_FIXES.items()
        if audit[name]
    ] + [i.model_dump() for i in result.issues]

    scores = {k: min(5, max(1, getattr(result, k))) for k in ("coverage", "accuracy", "clarity", "structure")}
    must_fix = sum(i["severity"] == "must_fix" for i in issues)
    revise = must_fix > 0 and state["revisions"] < DEPTHS[state["depth"]].revisions
    outcome = {
        "scores": scores,
        "issues": issues,
        "comment": result.comment,
        "approved": must_fix == 0,
        "revise": revise,
        "revisions": state["revisions"],
    }
    await runtime.context.db.update_run(state["run_id"], review=outcome)
    if revise:
        message = f"Sent back to the writer: {must_fix} to fix"
    elif must_fix:
        message = f"Accepted with {must_fix} open issues, because no revisions are left"
    else:
        message = "Approved"
    emit("done", message, scores=scores, issues=issues, approved=outcome["approved"])
    return {"review": outcome}


def after_review(state: ResearchState) -> str:
    return "write" if state["review"]["revise"] else "finish"
