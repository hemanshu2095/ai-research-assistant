"""The LangGraph workflow that connects the agents.

recall -> plan -> research (one per question, in parallel) -> analyse -> fact_check
                     ^                                                       |
                     +---------------- gaps or failed key claims ------------+
                                                                             |
                          finish <- approved - review <- write <-------------+
                                                 |         ^
                                                 +- revise +
"""

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import RetryPolicy

from .agents import Context
from .agents.analysis import analyse
from .agents.fact_checker import after_fact_check, fact_check
from .agents.memory import finish, recall
from .agents.planner import plan, send_researchers
from .agents.research import research
from .agents.reviewer import after_review, review
from .agents.writer import write
from .errors import is_transient
from .state import ResearchState


def build_graph(checkpointer: BaseCheckpointSaver | None = None) -> CompiledStateGraph:
    retry = RetryPolicy(max_attempts=3, initial_interval=1, retry_on=is_transient)
    graph = StateGraph(ResearchState, context_schema=Context)

    graph.add_node("recall", recall, retry_policy=retry)
    graph.add_node("plan", plan, retry_policy=retry)
    graph.add_node("research", research)  # handles its own failures, so one cannot stop the rest
    graph.add_node("analyse", analyse, retry_policy=retry)
    graph.add_node("fact_check", fact_check, retry_policy=retry)
    graph.add_node("write", write, retry_policy=retry)
    graph.add_node("review", review, retry_policy=retry)
    graph.add_node("finish", finish, retry_policy=retry)

    graph.add_edge(START, "recall")
    graph.add_edge("recall", "plan")
    graph.add_conditional_edges("plan", send_researchers, ["research"])
    graph.add_edge("research", "analyse")
    graph.add_edge("analyse", "fact_check")
    graph.add_conditional_edges("fact_check", after_fact_check, ["research", "write"])
    graph.add_edge("write", "review")
    graph.add_conditional_edges("review", after_review, ["write", "finish"])
    graph.add_edge("finish", END)
    return graph.compile(checkpointer=checkpointer)
