"""Writer Agent: writes the report from checked claims only, and revises it after review."""

from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.runtime import Runtime

from ..errors import AgentOutputError
from ..report import usable
from ..state import ResearchState
from ..textutil import count
from . import DATA_RULE, Context, emitter

INSTRUCTIONS = f"""You are the Writer in a research team. Write a clear report for an intelligent reader \
who does not know the subject.

Facts:
- Use only the claims you are given. They have been checked against sources. Add no other facts, \
numbers, names or dates, even ones you are sure of.
- After each statement, cite the claims it rests on, like this: [C4] or [C4, C7]. Cite in every \
paragraph and list item, including the summary.
- For a claim marked low confidence, or resting on one site, let the wording show it: "one report says".

Shape, in Markdown:
- Start with "## Summary": the answer to the topic in three to five sentences.
- Then sections with "##" headings. Follow the suggested sections where the claims allow, and drop a \
section that has no claims.
- If conflicts are given, add "## Where sources disagree".
- If open questions are given, end with "## What this report could not establish". Skip any that the \
claims do answer.
- Do not write a title, a source list or a conclusion that repeats the summary.
- Prefer paragraphs. Use a list or table only for things that are really parallel.
- Plain words, active verbs, no filler.

{DATA_RULE}"""


async def write(state: ResearchState, runtime: Runtime[Context]) -> dict[str, Any]:
    emit = emitter(runtime, "writer")
    claims = usable(state["claims"])
    revising = bool(state.get("review"))
    emit(
        "start",
        "Revising the draft after review"
        if revising
        else f"Writing from {count(len(claims), 'checked claim')}",
    )

    listing = "\n".join(
        f'<claim id="{c["id"]}" theme="{c["theme"]}" importance="{c["importance"]}" '
        f'confidence="{c["confidence"]}" sites="{", ".join(sorted({e["site"] for e in c["evidence"]}))}">'
        f"{c['text']}</claim>"
        for c in claims
    )
    analysis = state["analysis"]
    parts = [
        f"<topic>{state['topic']}</topic>",
        f"<suggested_sections>{'; '.join(state['plan']['sections'])}</suggested_sections>",
        listing,
        _bullets("conflicts", analysis["conflicts"]),
        _bullets("open_questions", [*analysis["gaps"], *(p["question"] for p in state.get("problems", []))]),
    ]
    if revising:
        issues = [f"({i['severity']}) {i['problem']} Fix: {i['fix']}" for i in state["review"]["issues"]]
        parts += [
            f"<draft>\n{state['draft']}\n</draft>",
            _bullets("review_issues", issues),
            "Rewrite the draft so that every issue is fixed. Keep what already works. "
            "Return the full report.",
        ]
    model = runtime.context.models.smart
    reply = await model.ainvoke([SystemMessage(INSTRUCTIONS), HumanMessage("\n".join(p for p in parts if p))])
    draft = reply.text.strip().removeprefix("```markdown").removesuffix("```").strip()
    if not draft:
        raise AgentOutputError("The writer returned an empty report.")
    emit("done", f"{'Revised draft' if revising else 'First draft'}: {len(draft.split())} words")
    return {"draft": draft, "revisions": state["revisions"] + (1 if revising else 0)}


def _bullets(tag: str, items: list[str]) -> str:
    return f"<{tag}>\n" + "\n".join(f"- {item}" for item in items) + f"\n</{tag}>" if items else ""
