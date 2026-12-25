"""The state that flows through the graph.

LangGraph saves this to PostgreSQL after every step, so it holds plain dicts and lists only. Page
text is not kept here: it lives in the `sources` table and the state refers to it by number.
"""

import operator
from typing import Annotated, Any, TypedDict


class ResearchTask(TypedDict):
    id: str
    question: str
    why: str


class ResearchState(TypedDict, total=False):
    run_id: str
    topic: str
    depth: str
    today: str

    memories: list[dict[str, Any]]
    plan: dict[str, Any]
    round: int
    tasks: list[ResearchTask]

    # Parallel researchers all write to these two, so each has a reducer that appends.
    findings: Annotated[list[dict[str, Any]], operator.add]
    problems: Annotated[list[dict[str, str]], operator.add]

    analysis: dict[str, Any]
    claims: list[dict[str, Any]]
    draft: str
    review: dict[str, Any]
    revisions: int


class ResearchTaskState(TypedDict):
    """What one parallel researcher receives, through LangGraph's Send."""

    run_id: str
    topic: str
    depth: str
    today: str
    task: ResearchTask
