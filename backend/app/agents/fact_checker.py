"""Fact Checker Agent: checks every claim against the saved source text before anyone writes with it.

Two layers. First a program looks for each quote in the page it is said to come from, which catches
invented quotes without trusting a model. Then a second, stronger model judges whether the passage
around the quote really supports the claim.
"""

import asyncio
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.runtime import Runtime
from langgraph.types import Send

from ..config import DEPTHS
from ..errors import DeadEnd
from ..report import usable
from ..schemas import ClaimCheck, FactCheck
from ..state import ResearchState
from ..textutil import count, domain, in_context, keywords
from . import DATA_RULE, Context, emitter
from .planner import send_researchers

BATCH = 6
MAX_FOLLOW_UPS = 3

INSTRUCTIONS = f"""You are the Fact Checker in a research team. You did not do the research, and you \
trust nothing but the evidence shown. For each claim, compare it with its passages and decide:

- supported: the passages state it, including every number, date, name and qualifier.
- partly: the passages support a weaker or narrower version. Write that version as corrected_claim.
- unsupported: the passages do not show it, even if you believe it is true.
- contradicted: the passages say otherwise.

Watch for claims that turn "may" into "does", one case into a general rule, or a company's own \
statement into an established fact. Check every claim you are given.

{DATA_RULE}"""


async def fact_check(state: ResearchState, runtime: Runtime[Context]) -> dict[str, Any]:
    emit = emitter(runtime, "fact_checker")
    claims = state["claims"]
    emit("start", f"Checking {count(len(claims), 'claim')} against the sources")

    findings = {f["id"]: f for f in state["findings"]}
    sources = await runtime.context.db.get_sources(state["run_id"])
    checked = [_with_evidence(claim, findings, sources) for claim in claims]

    to_judge = [c for c in checked if c["evidence"]]
    batches = [to_judge[i : i + BATCH] for i in range(0, len(to_judge), BATCH)]
    answers = await asyncio.gather(*(_judge(batch, runtime.context) for batch in batches))
    verdicts = {check.claim_id: check for answer in answers for check in answer.checks}

    for claim in checked:
        _apply(claim, verdicts.get(claim["id"]))
        emit("verdict", claim["text"], claim=claim["id"], verdict=claim["verdict"], reason=claim["reason"])

    good = usable(checked)
    follow_ups = _follow_ups(state, checked)
    if not good and not follow_ups:
        raise DeadEnd("No claim could be confirmed against its source, so there is nothing to report.")

    await runtime.context.db.update_run(state["run_id"], claims=checked)
    message = f"{len(good)} of {len(checked)} claims hold up"
    if follow_ups:
        message += f", {count(len(follow_ups), 'question')} sent back to research"
    emit("done", message, usable=len(good), rejected=len(checked) - len(good), tasks=follow_ups)
    return {
        "claims": checked,
        "tasks": follow_ups,
        "round": state["round"] + (1 if follow_ups else 0),
    }


def _with_evidence(claim: dict, findings: dict[str, dict], sources: dict[int, dict]) -> dict[str, Any]:
    """Layer one: keeps only the quotes that really appear in their source."""
    evidence, passages = [], []
    for finding_id in claim["finding_ids"]:
        finding = findings[finding_id]
        source = sources[finding["source"]]
        # Two researchers often quote the same line of the same page. That is one piece of evidence.
        words = keywords(finding["quote"])
        if any(e["source"] == source["n"] and keywords(e["quote"]) == words for e in evidence):
            continue
        passage = in_context(f"{source['snippet']}\n\n{source['content']}", finding["quote"])
        if passage:
            evidence.append(
                {
                    "source": source["n"],
                    "title": source["title"],
                    "url": source["url"],
                    "site": domain(source["url"]),
                    "published": source["published"],
                    "quote": finding["quote"],
                }
            )
            passages.append(f'<passage site="{domain(source["url"])}">{passage}</passage>')
    return {**claim, "evidence": evidence, "passages": passages}


async def _judge(batch: list[dict[str, Any]], context: Context) -> FactCheck:
    """Layer two: asks the stronger model whether the passages support each claim."""
    listing = "\n".join(
        f'<claim id="{c["id"]}">\n{c["text"]}\n' + "\n".join(c["passages"]) + "\n</claim>" for c in batch
    )
    return await context.models.structured(
        context.models.smart, FactCheck, [SystemMessage(INSTRUCTIONS), HumanMessage(listing)]
    )


def _apply(claim: dict[str, Any], check: ClaimCheck | None) -> None:
    claim.pop("passages")
    if not claim["evidence"]:
        verdict, reason = "unsupported", "The quote given for this claim is not in the source."
    elif check is None:
        # Anything the model skipped counts as unproven rather than as fine.
        verdict, reason = "unsupported", "The fact checker returned no verdict for this claim."
    else:
        verdict, reason = check.verdict, check.reason
        if verdict == "partly":
            if check.corrected_claim.strip():
                claim["original"], claim["text"] = claim["text"], check.corrected_claim.strip()
            else:
                verdict = "unsupported"
    sites = {e["site"] for e in claim["evidence"]}
    confidence = "none"
    if verdict == "supported":
        confidence = "high" if len(sites) > 1 else "medium"
    elif verdict == "partly":
        confidence = "medium" if len(sites) > 1 else "low"
    claim.update(verdict=verdict, reason=reason, confidence=confidence)


def _follow_ups(state: ResearchState, claims: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Decides what is worth another round: failed key claims first, then gaps in the analysis."""
    if state["round"] >= DEPTHS[state["depth"]].rounds:
        return []
    questions = [
        (f"What do reliable sources say about this claim: {c['text']}", "A key claim could not be confirmed")
        for c in claims
        if c["importance"] == "high" and c["verdict"] in ("unsupported", "contradicted")
    ]
    questions += [(gap, "The first findings left this open") for gap in state["analysis"]["gaps"]]
    return [
        {"id": f"R{state['round'] + 1}Q{i}", "question": question, "why": why}
        for i, (question, why) in enumerate(questions[:MAX_FOLLOW_UPS], 1)
    ]


def after_fact_check(state: ResearchState) -> list[Send] | str:
    return send_researchers(state) if state["tasks"] else "write"
