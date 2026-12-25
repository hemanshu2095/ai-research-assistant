"""The language models, and one helper that gets validated structured output from them."""

from dataclasses import dataclass
from typing import TypeVar

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from .config import Settings
from .errors import AgentOutputError

Output = TypeVar("Output", bound=BaseModel)


@dataclass(frozen=True)
class Models:
    fast: BaseChatModel  # planner, research, analysis
    smart: BaseChatModel  # fact checker, writer, reviewer
    method: str = "json_schema"

    async def structured(
        self, model: BaseChatModel, schema: type[Output], messages: list[BaseMessage]
    ) -> Output:
        """Asks for a reply that matches `schema`, and gives the model one chance to repair it."""
        runnable = model.with_structured_output(schema, method=self.method, include_raw=True)
        result = await runnable.ainvoke(messages)
        if result["parsed"] is not None:
            return result["parsed"]

        problem = str(result["parsing_error"] or "the reply was empty")[:800]
        repair = HumanMessage(
            f"Your last reply could not be used: {problem}\n"
            "Answer the same request again, matching the required format exactly."
        )
        result = await runnable.ainvoke([*messages, repair])
        if result["parsed"] is not None:
            return result["parsed"]
        raise AgentOutputError(f"The model twice failed to return a valid {schema.__name__}.")


def build_models(settings: Settings) -> Models:
    if settings.demo_mode:
        from .demo import DemoChatModel

        return Models(fast=DemoChatModel(), smart=DemoChatModel())

    def make(name: str) -> ChatOpenAI:
        # max_retries covers rate limits, timeouts and server errors, with exponential backoff.
        return ChatOpenAI(
            model=name,
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url or None,
            timeout=120,
            max_retries=4,
        )

    return Models(
        fast=make(settings.openai_model),
        smart=make(settings.openai_smart_model),
        method=settings.structured_output,
    )
