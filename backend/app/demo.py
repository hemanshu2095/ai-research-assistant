"""Demo mode: the real graph, database and checks, with a scripted model and built-in sample pages.

Nothing here is research. It exists so the project can be shown and tested without keys or cost. The
script makes three deliberate mistakes so that the safeguards have something to catch:

1. a finding with an invented quote, which the Fact Checker's quote check rejects;
2. a claim that goes further than its source, which the Fact Checker narrows;
3. a number the Writer made up, which the Reviewer sends back.
"""

import asyncio
import re
from typing import Any

from langchain_core.callbacks import AsyncCallbackManagerForLLMRun, CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable, RunnableLambda

from .search import Recency
from .textutil import keywords

DEMO_TOPIC = "How AI agents plan, use tools and remember"
DELAY = 0.9  # seconds per step, so the progress view can be followed. Tests set this to 0.

PAGES: list[dict[str, str]] = [
    {
        "url": "https://papers.example.com/reasoning-and-acting",
        "title": "Sample note: reasoning and acting together",
        "date": "2022-10-06",
        "about": "agents plan task correct mistakes reasoning acting",
        "text": "The ReAct approach, published in 2022, has a language model alternate between short "
        "reasoning steps and actions such as a search. Each action returns an observation, and the "
        "model uses that observation to decide what to do next.\n\n"
        "On the ALFWorld household-task benchmark, the authors report a success rate 34 percentage "
        "points above imitation and reinforcement learning methods.",
    },
    {
        "url": "https://handbook.example.org/agent-loop",
        "title": "Sample handbook: the agent loop",
        "date": "2025-03-11",
        "about": "agents plan task loop language models decide call external tools",
        "text": "Most agents run a simple loop: the model picks a tool, the program runs it, and the "
        "result goes back to the model. The model never runs anything itself.\n\n"
        "The loop needs a hard limit on steps, because a model that is stuck will otherwise keep "
        "calling tools. Splitting a goal into sub-questions first lets independent parts run in "
        "parallel.",
    },
    {
        "url": "https://papers.example.com/reflection",
        "title": "Sample note: learning from failed attempts",
        "date": "2023-03-20",
        "about": "agents correct mistakes failed reflection",
        "text": "Reflexion, published in 2023, lets an agent write itself a note about why an attempt "
        "failed before it tries again. The authors report 91% accuracy on the HumanEval coding "
        "benchmark, against 80% for GPT-4 without the method.",
    },
    {
        "url": "https://papers.example.com/learning-tools",
        "title": "Sample note: models that learn to use tools",
        "date": "2023-02-09",
        "about": "language models decide call external tools",
        "text": "Toolformer, published in 2023, showed that a language model can learn when to call "
        "external tools such as a calculator, a search engine and a calendar. The model decides which "
        "tool to call, when to call it and what to pass to it.",
    },
    {
        "url": "https://review.example.net/agent-memory",
        "title": "Sample review: two kinds of agent memory",
        "date": "2025-06-02",
        "about": "agents keep short term long memory",
        "text": "Short-term memory is the text in the model's context window. Long-term memory is kept "
        "in an outside store and searched when it is needed.\n\n"
        "A bigger window does not remove the need for the second kind. Models tend to use information "
        "at the start and end of a long context better than information in the middle.",
    },
    {
        "url": "https://papers.example.com/simulated-characters",
        "title": "Sample note: simulated characters with a memory stream",
        "date": "2023-04-07",
        "about": "agents keep memory long term stream",
        "text": "In a 2023 study, 25 simulated characters kept a memory stream of everything they "
        "observed. They retrieved entries by recency, importance and relevance, and planned their days "
        "from what came back.",
    },
    {
        "url": "https://review.example.net/hidden-instructions",
        "title": "Sample review: instructions hidden in web pages",
        "date": "2025-01-22",
        "about": "protected instructions hidden web pages injection",
        "text": "A web page can contain text that tells an agent to do something its user never asked "
        "for. This is called indirect prompt injection.\n\n"
        "Treating retrieved text as data, limiting what tools can do and asking a person to confirm "
        "risky actions all reduce the harm. None of them removes the risk.",
    },
]

QUESTIONS = [
    ("How do AI agents plan a task and correct their own mistakes?", "Covers planning and recovery"),
    ("How do language models decide when to call external tools?", "Explains tool calling"),
    ("How do AI agents keep short-term and long-term memory?", "Separates the two kinds of memory"),
]
SECURITY_GAP = "How can agents be protected from instructions hidden in web pages?"
OPEN_GAP = "How often do agents finish long, real-world jobs without help?"

# Page address -> (statement, quote). The third handbook quote is not on that page, on purpose.
FINDINGS: dict[str, list[tuple[str, str]]] = {
    "reasoning-and-acting": [
        ("ReAct alternates reasoning steps with actions and uses each result to choose the next step",
         "the model uses that observation to decide what to do next"),
        ("ReAct beat imitation and reinforcement learning by 34 percentage points on ALFWorld",
         "a success rate 34 percentage points above imitation and reinforcement learning methods"),
    ],
    "agent-loop": [
        ("In the agent loop, the program runs the tool and passes the result back to the model",
         "the model picks a tool, the program runs it, and the result goes back to the model"),
        ("The agent loop needs a hard limit on steps",
         "a model that is stuck will otherwise keep calling tools"),
        ("Agents complete 97% of office tasks without help",
         "agents complete 97 percent of routine office tasks without any human help"),
    ],
    "reflection": [
        ("Reflexion scored 91% on HumanEval, against 80% for GPT-4 without it",
         "91% accuracy on the HumanEval coding benchmark, against 80% for GPT-4 without the method"),
    ],
    "learning-tools": [
        ("Toolformer showed that a model can learn when to call tools",
         "a language model can learn when to call external tools such as a calculator"),
    ],
    "agent-memory": [
        ("Long-term memory sits outside the model and is searched when needed",
         "Long-term memory is kept in an outside store and searched when it is needed"),
        ("Models use the middle of a long context less well",
         "better than information in the middle"),
    ],
    "simulated-characters": [
        ("25 simulated characters retrieved memories by recency, importance and relevance",
         "They retrieved entries by recency, importance and relevance"),
    ],
    "hidden-instructions": [
        ("Web pages can carry instructions aimed at an agent",
         "A web page can contain text that tells an agent to do something its user never asked for"),
        ("Known defences reduce the harm but do not remove the risk",
         "None of them removes the risk"),
    ],
}  # fmt: skip

# Key -> (claim, theme, importance, statements it rests on).
CLAIMS: dict[str, tuple[str, str, str, list[str]]] = {
    "loop": (
        "An agent works in a loop: the model chooses an action, a program carries it out, and the result "
        "shapes the model's next step", "Planning", "high",
        ["ReAct alternates reasoning steps with actions and uses each result to choose the next step",
         "In the agent loop, the program runs the tool and passes the result back to the model"]),
    "react": (
        "On the ALFWorld benchmark, the 2022 ReAct method succeeded 34 percentage points more often than "
        "imitation and reinforcement learning methods", "Planning", "medium",
        ["ReAct beat imitation and reinforcement learning by 34 percentage points on ALFWorld"]),
    "limit": (
        "An agent loop needs a hard limit on steps, because a stuck model keeps calling tools",
        "Planning", "medium", ["The agent loop needs a hard limit on steps"]),
    "reflect": (
        "Reflecting on failures makes agents better at every kind of task", "Planning", "medium",
        ["Reflexion scored 91% on HumanEval, against 80% for GPT-4 without it"]),
    "office": (
        "Agents complete 97% of office tasks without help", "Reliability", "medium",
        ["Agents complete 97% of office tasks without help"]),
    "tools": (
        "Language models can learn when to call outside tools such as a calculator or a search engine, as "
        "Toolformer showed in 2023", "Tool use", "high",
        ["Toolformer showed that a model can learn when to call tools"]),
    "store": (
        "Long-term memory sits outside the model, in a store that is searched when it is needed",
        "Memory", "high",
        ["Long-term memory sits outside the model and is searched when needed"]),
    "middle": (
        "Models tend to use the start and end of a long context better than the middle", "Memory",
        "medium", ["Models use the middle of a long context less well"]),
    "characters": (
        "In a 2023 study, 25 simulated characters picked memories by recency, importance and relevance",
        "Memory", "medium",
        ["25 simulated characters retrieved memories by recency, importance and relevance"]),
    "injection": (
        "A web page can carry hidden instructions that an agent may follow against its user's wishes",
        "Risks", "high", ["Web pages can carry instructions aimed at an agent"]),
    "defence": (
        "Treating web text as data, limiting tools and asking for confirmation reduce the harm of hidden "
        "instructions, but do not remove the risk", "Risks", "high",
        ["Known defences reduce the harm but do not remove the risk"]),
}  # fmt: skip
NARROWED = (
    "In one 2023 study, an agent that wrote notes on its failed attempts scored 91% on a coding "
    "benchmark, against 80% for GPT-4 without the method"
)

DRAFT = """## Summary

An AI agent is a language model placed in a loop: it chooses an action, a program carries it out, and the \
result shapes the next step [loop]. Models can learn when to call outside tools [tools]. What an agent \
must keep for longer than one task goes into a store outside the model [store].

## How agents plan

The model never acts directly. It picks a step, and ordinary code runs it and hands back the result \
[loop]. {number}In one test of household tasks, this approach succeeded 34 percentage points more often \
than imitation and reinforcement learning methods [react].

Two habits make the loop dependable. One is a hard limit on steps, because a model that is stuck keeps \
calling tools [limit]. The other is learning from failure: in one study, an agent that wrote notes on its \
failed attempts scored 91% on a coding benchmark, against 80% for GPT-4 without the method [reflect].

## How agents use tools

Tools give a model what its training lacks, such as exact arithmetic or current information. Toolformer \
showed in 2023 that a model can learn for itself when a calculator or a search engine is worth calling \
[tools].

## How agents remember

Long-term memory is a searchable store outside the model [store]. One study gave 25 simulated characters \
such a store, and they picked memories by recency, importance and relevance [characters].

A larger context window does not replace it, because models tend to use the start and end of a long \
context better than the middle [middle].
"""
RISKS = """
## What can go wrong

An agent that reads the web can meet text written to steer it, and may follow it against its user's \
wishes [injection]. Treating web text as data, limiting tools and asking for confirmation all help, but \
one review found that none of them removes the risk [defence].
"""


class DemoSearch:
    async def search(self, query: str, recency: Recency) -> list[dict[str, Any]]:
        await asyncio.sleep(DELAY)
        wanted = keywords(query)
        scored = [(len(wanted & keywords(page["about"])), page) for page in PAGES]
        best = sorted((s for s in scored if s[0] > 1), key=lambda s: -s[0])[:3]
        return [
            {
                "url": page["url"],
                "title": page["title"],
                "published_date": page["date"],
                "content": page["text"].split("\n\n")[0],
            }
            for _, page in best
        ]

    async def read(self, url: str) -> str:
        await asyncio.sleep(DELAY)
        return next(page["text"] for page in PAGES if page["url"] == url)


class DemoChatModel(BaseChatModel):
    """Follows a script instead of thinking. It reads ids and numbers from the real prompts."""

    @property
    def _llm_type(self) -> str:
        return "demo"

    def bind_tools(self, tools: Any, **kwargs: Any) -> Runnable:
        return self.bind(use_tools=True)

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Runnable:
        async def answer(messages: list[BaseMessage]) -> dict[str, Any]:
            await asyncio.sleep(DELAY)
            parsed = schema.model_validate(structured_reply(schema.__name__, join(messages)))
            return {"raw": None, "parsed": parsed, "parsing_error": None}

        return RunnableLambda(answer)

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        await asyncio.sleep(DELAY)
        return self._generate(messages, **kwargs)

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        reply = next_tool_step(messages) if kwargs.get("use_tools") else AIMessage(draft(join(messages)))
        return ChatResult(generations=[ChatGeneration(message=reply)])


def join(messages: list[BaseMessage]) -> str:
    return "\n".join(m.text for m in messages)


def next_tool_step(messages: list[BaseMessage]) -> AIMessage:
    """Search, then read the first result, then stop."""
    results = [m for m in messages if isinstance(m, ToolMessage)]
    if not results:
        question = re.search(r"<question>(.*?)</question>", join(messages), re.S).group(1)
        call = {"name": "web_search", "args": {"query": question.rstrip("?")}, "id": "call_search"}
    elif len(results) == 1 and (first := re.match(r"\[(\d+)\]", results[0].text)):
        call = {"name": "read_page", "args": {"source": int(first.group(1))}, "id": "call_read"}
    else:
        return AIMessage("DONE")
    return AIMessage("", tool_calls=[call])


def structured_reply(schema: str, prompt: str) -> dict[str, Any]:
    if schema == "Plan":
        return {
            "title": DEMO_TOPIC,
            "questions": [{"question": q, "why": why} for q, why in QUESTIONS],
            "sections": ["How agents plan", "How agents use tools", "How agents remember"],
        }

    if schema == "FindingSet":
        findings = []
        for number, title in re.findall(r'<source number="(\d+)".*?>\n(.*?)\n', prompt):
            page = next(p for p in PAGES if p["title"] == title)
            for claim, quote in FINDINGS[page["url"].rsplit("/", 1)[1]]:
                if quote in prompt or "97" in quote:
                    findings.append({"claim": claim, "source": int(number), "quote": quote})
        return {"findings": findings, "unanswered": ""}

    if schema == "Analysis":
        ids: dict[str, list[str]] = {}
        for finding_id, statement in re.findall(r'<finding id="(.*?)".*?>(.*?)</finding>', prompt):
            ids.setdefault(statement, []).append(finding_id)
        claims = []
        for text, theme, importance, statements in CLAIMS.values():
            if support := [i for s in statements for i in ids.get(s, [])]:
                claims.append(
                    {"claim": text, "theme": theme, "finding_ids": support, "importance": importance}
                )
        has_security = "Web pages can carry instructions aimed at an agent" in ids
        return {
            "summary": "Agents combine a reasoning loop, tools and an outside memory.",
            "claims": claims,
            "conflicts": [],
            "gaps": [OPEN_GAP] if has_security else [SECURITY_GAP],
        }

    if schema == "FactCheck":
        checks = []
        for claim_id, text in re.findall(r'<claim id="(.*?)">\n(.*?)\n', prompt):
            too_broad = text == CLAIMS["reflect"][0]
            checks.append(
                {
                    "claim_id": claim_id,
                    "verdict": "partly" if too_broad else "supported",
                    "reason": "The source covers one coding benchmark, not every kind of task."
                    if too_broad
                    else "The passage states this directly.",
                    "corrected_claim": NARROWED if too_broad else "",
                }
            )
        return {"checks": checks}

    if schema == "Review":
        return {
            "coverage": 4, "accuracy": 5, "clarity": 4, "structure": 4, "issues": [],
            "comment": "Answers the three planned questions and stays within the checked claims.",
        }  # fmt: skip

    raise ValueError(f"The demo has no script for {schema}")


def draft(prompt: str) -> str:
    ids = {text: i for i, text in re.findall(r'<claim id="(.*?)".*?>(.*?)</claim>', prompt)}
    texts = {key: claim[0] for key, claim in CLAIMS.items()} | {"reflect": NARROWED}
    revising = "<review_issues>" in prompt
    text = DRAFT.replace("{number}", "" if revising else "About 1,200 teams now work this way. ")
    if texts["injection"] in ids:
        text += RISKS
    if gaps := re.search(r"<open_questions>\n(.*?)\n</open_questions>", prompt, re.S):
        text += f"\n## What this report could not establish\n\n{gaps.group(1)}\n"
    for key, claim in texts.items():
        text = text.replace(f"[{key}]", f"[{ids[claim]}]" if claim in ids else "")
    return text
