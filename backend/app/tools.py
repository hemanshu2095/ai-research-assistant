"""The tools the Research Agent can call.

The model decides which tool to call and with what. The limits, the bookkeeping and the error
handling are in code, so a confused model cannot loop forever or open an address it made up.
"""

import asyncio
from collections.abc import Callable
from typing import Annotated

from langchain_core.messages import ToolCall, ToolMessage
from langchain_core.tools import BaseTool, tool

from .config import Depth
from .db import Database
from .errors import explain, is_fatal
from .search import Recency, SearchClient
from .textutil import best_passages, count, domain

PAGE_CHARS = 6_000  # how much of one page the model sees
STORED_CHARS = 200_000  # how much is kept for checking quotes
TOOL_TIMEOUT = 60


class Toolbox:
    """One researcher's tools, with its own call limits."""

    def __init__(
        self, *, run_id: str, question: str, limits: Depth, db: Database, search: SearchClient,
        emit: Callable[..., None],
    ):  # fmt: skip
        self.run_id = run_id
        self.question = question
        self.db = db
        self.client = search
        self.emit = emit
        self.searches_left = limits.searches
        self.reads_left = limits.reads
        self.seen: set[int] = set()
        self.tools: dict[str, BaseTool] = {t.name: t for t in self._make_tools()}

    def _make_tools(self) -> list[BaseTool]:
        @tool
        async def web_search(
            query: Annotated[str, "Search words, as you would type them into a search engine"],
            recency: Annotated[Recency, "Only show pages from the last week, month or year"] = "any",
        ) -> str:
            """Search the web. Returns numbered results, each with a title, address and short extract."""
            if self.searches_left <= 0:
                return "No searches left. Read a page you already found, or finish."
            self.searches_left -= 1
            self.emit("tool", f"Searching for “{query}”", tool="web_search")
            results = await self.client.search(query, recency)
            lines = []
            for result in results:
                snippet = (result.get("content") or "").strip()
                if not snippet or not result.get("url"):
                    continue
                n = await self.db.add_source(
                    self.run_id, result["url"], result.get("title") or result["url"],
                    result.get("published_date"), snippet,
                )  # fmt: skip
                self.seen.add(n)
                date = f" ({result['published_date']})" if result.get("published_date") else ""
                lines.append(f"[{n}] {result.get('title')}{date}\n{result['url']}\n{snippet[:900]}")
            self.emit(
                "info", f"Found {count(len(lines), 'page')}", tool="web_search", sources=sorted(self.seen)
            )
            return "\n\n".join(lines) or "No results. Try different words."

        @tool
        async def read_page(
            source: Annotated[int, "The number of a search result, such as 3"],
        ) -> str:
            """Read the full text of a page that a search returned."""
            if source not in self.seen:
                return f"There is no result numbered {source}. Use a number from your search results."
            if self.reads_left <= 0:
                return "No page reads left. Finish with what you have."
            self.reads_left -= 1
            page = (await self.db.get_sources(self.run_id, [source]))[source]
            self.emit("tool", f"Reading {domain(page['url'])}", tool="read_page", source=source)
            content = page["content"] or (await self.client.read(page["url"])).replace("\x00", "")
            if not content.strip():
                return "That page has no readable text. Try another one."
            await self.db.set_source_content(self.run_id, source, content[:STORED_CHARS])
            return f"[{source}] {page['title']}\n\n{best_passages(content, self.question, PAGE_CHARS)}"

        return [web_search, read_page]

    async def run(self, call: ToolCall) -> ToolMessage:
        """Runs one tool call. Failures go back to the model as text so it can try something else."""
        chosen = self.tools.get(call["name"])
        if chosen is None:
            text = f"There is no tool called {call['name']}. Use one of: {', '.join(self.tools)}."
        else:
            try:
                async with asyncio.timeout(TOOL_TIMEOUT):
                    text = await chosen.ainvoke(call["args"])
            except Exception as exc:
                if is_fatal(exc):
                    raise
                reason = "It took too long." if isinstance(exc, TimeoutError) else explain(exc)
                self.emit("warning", f"{call['name']} failed: {reason}", tool=call["name"])
                text = f"The tool failed: {reason} Try another query or page, or finish."
        return ToolMessage(content=text, tool_call_id=call["id"], name=call["name"])
