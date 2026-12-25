"""Web search and page reading through Tavily."""

from typing import Any, Literal, Protocol

from tavily import AsyncTavilyClient

from .config import Settings

Recency = Literal["any", "week", "month", "year"]


class SearchClient(Protocol):
    async def search(self, query: str, recency: Recency) -> list[dict[str, Any]]: ...

    async def read(self, url: str) -> str: ...


class TavilySearch:
    """Without an API key, tavily-python uses Tavily's rate-limited keyless access."""

    def __init__(self, settings: Settings):
        self._client = AsyncTavilyClient(
            api_key=settings.tavily_api_key or None,
            api_base_url=settings.tavily_base_url or None,
        )

    async def search(self, query: str, recency: Recency) -> list[dict[str, Any]]:
        response = await self._client.search(
            query,
            max_results=5,
            time_range=None if recency == "any" else recency,
            include_published_date=True,
        )
        return response.get("results", [])

    async def read(self, url: str) -> str:
        response = await self._client.extract([url], format="markdown")
        results = response.get("results", [])
        return (results[0].get("raw_content") or "") if results else ""


def build_search(settings: Settings) -> SearchClient:
    if settings.demo_mode:
        from .demo import DemoSearch

        return DemoSearch()
    return TavilySearch(settings)
