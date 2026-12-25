"""Analysis Agent: merges everyone's findings into claims, and spots conflicts and gaps."""

from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.runtime import Runtime

from ..errors import DeadEnd
from ..schemas import Analysis
from ..state import ResearchState
from ..textutil import count
from . import DATA_RULE, Context, emitter

MAX_CLAIMS = 24

INSTRUCTIONS = f"""You are the Analysis Agent in a research team. Several researchers worked separately. \
Turn their findings into the claims a report should make.

- Merge findings that say the same thing into one claim, and list the id of every finding behind it.
- A claim must not go further than its findings. Keep exact numbers, dates and qualifiers.
- Mark a claim high when the report would be wrong or empty without it.
- Record real disagreements between sources instead of picking a side.
- Give at most three gaps: questions that matter to the topic and that the findings do not answer.
- Give at most {MAX_CLAIMS} claims.

{DATA_RULE}"""


async def analyse(state: ResearchState, runtime: Runtime[Context]) -> dict[str, Any]:
    emit = emitter(runtime, "analysis")
    findings = state.get("findings", [])
    if not findings:
        reasons = " ".join(dict.fromkeys(p["reason"] for p in state.get("problems", [])))
        raise DeadEnd(f"The research turned up nothing to report on. {reasons}"[:600])
    emit("start", f"Comparing {count(len(findings), 'finding')}")

    listing = "\n".join(
        f'<finding id="{f["id"]}" source="{f["source"]}">{f["claim"]}</finding>' for f in findings
    )
    questions = "\n".join(f"- {q['question']}" for q in state["plan"]["questions"])
    models = runtime.context.models
    result = await models.structured(
        models.fast,
        Analysis,
        [
            SystemMessage(INSTRUCTIONS),
            HumanMessage(
                f"<topic>{state['topic']}</topic>\n<questions>\n{questions}\n</questions>\n{listing}"
            ),
        ],
    )
    known = {f["id"] for f in findings}
    claims = []
    for claim in result.claims[:MAX_CLAIMS]:
        # A claim that points at no real finding has nothing behind it, so it goes no further.
        ids = [i for i in dict.fromkeys(claim.finding_ids) if i in known]
        if ids:
            claims.append(
                {
                    "id": f"C{len(claims) + 1}",
                    "text": claim.claim,
                    "theme": claim.theme,
                    "importance": claim.importance,
                    "finding_ids": ids,
                }
            )
    analysis = result.model_dump(include={"summary", "conflicts", "gaps"})
    emit(
        "done",
        f"Drew {count(len(claims), 'claim')}, saw {count(len(result.conflicts), 'conflict')} "
        f"and {count(len(result.gaps), 'gap')}",
        claims=len(claims),
        conflicts=result.conflicts,
        gaps=result.gaps,
    )
    return {"analysis": analysis, "claims": claims}
