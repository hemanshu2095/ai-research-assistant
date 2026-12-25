"""Settings, read from environment variables or the .env file in the project root."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")

    openai_api_key: str = ""
    openai_base_url: str = ""
    openai_model: str = "gpt-6-luna"
    openai_smart_model: str = "gpt-6.1-terra"
    structured_output: Literal["json_schema", "function_calling", "json_mode"] = "json_schema"

    tavily_api_key: str = ""
    tavily_base_url: str = ""

    database_url: str = "postgresql://research:research@localhost:5432/research"

    demo_mode: bool = False
    max_parallel_runs: int = 2
    host: str = "127.0.0.1"
    port: int = 8000


@dataclass(frozen=True)
class Depth:
    """How much work one run may do. These are hard limits enforced in code, not suggestions."""

    questions: int  # sub-questions the planner may create
    rounds: int  # research rounds, counting the first
    searches: int  # web searches per sub-question
    reads: int  # full pages read per sub-question
    revisions: int  # times the reviewer may send the draft back


DEPTHS: dict[str, Depth] = {
    "quick": Depth(questions=3, rounds=1, searches=1, reads=1, revisions=1),
    "standard": Depth(questions=4, rounds=2, searches=2, reads=2, revisions=1),
    "deep": Depth(questions=6, rounds=3, searches=3, reads=3, revisions=2),
}


@lru_cache
def get_settings() -> Settings:
    return Settings()
