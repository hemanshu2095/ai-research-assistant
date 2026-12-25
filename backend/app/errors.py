"""Turns library exceptions into messages a person can act on, and decides what is worth retrying."""

import asyncio

import httpx
import openai
import psycopg
from tavily.errors import InvalidAPIKeyError, UsageLimitExceededError


class ResearchError(Exception):
    """An expected failure whose message is safe and useful to show as it is."""


class DeadEnd(ResearchError):
    """The run cannot continue from where it is. Trying again has to start from the beginning."""


class AgentOutputError(ResearchError):
    """An agent's reply did not match its schema, even after one repair attempt."""


def _out_of_credit(exc: Exception) -> bool:
    return isinstance(exc, openai.RateLimitError) and "insufficient_quota" in str(exc)


def is_transient(exc: Exception) -> bool:
    """True when running the same step again could succeed."""
    if _out_of_credit(exc):
        return False
    return isinstance(
        exc,
        (
            AgentOutputError,
            openai.APIConnectionError,
            openai.InternalServerError,
            openai.RateLimitError,
            httpx.TransportError,
        ),
    )


def is_fatal(exc: Exception) -> bool:
    """True when every other step would hit the same wall, so the run should stop now."""
    return _out_of_credit(exc) or isinstance(
        exc,
        (
            openai.AuthenticationError,
            openai.PermissionDeniedError,
            openai.NotFoundError,
            InvalidAPIKeyError,
            psycopg.OperationalError,
        ),
    )


def explain(exc: Exception) -> str:
    if isinstance(exc, ResearchError):
        return str(exc)
    if _out_of_credit(exc):
        return "Your OpenAI account has no credit left. Add credit, then resume this run."
    if isinstance(exc, openai.AuthenticationError):
        return "OpenAI rejected the API key. Check OPENAI_API_KEY in .env and restart the server."
    if isinstance(exc, openai.PermissionDeniedError):
        return "Your OpenAI key is not allowed to use this model. Change OPENAI_MODEL in .env."
    if isinstance(exc, openai.NotFoundError):
        return "OpenAI does not recognise the model name. Check OPENAI_MODEL and OPENAI_SMART_MODEL in .env."
    if isinstance(exc, openai.BadRequestError):
        return f"OpenAI refused the request: {str(exc)[:300]}"
    if isinstance(exc, openai.RateLimitError):
        return "OpenAI's rate limit was hit repeatedly. Wait a minute, then resume this run."
    if isinstance(exc, (openai.APITimeoutError, asyncio.TimeoutError)):
        return "A step took too long and was stopped. Resume the run to try it again."
    if isinstance(exc, openai.APIConnectionError):
        return "Could not reach OpenAI. Check your internet connection, then resume this run."
    if isinstance(exc, InvalidAPIKeyError):
        return "Tavily rejected the API key. Check TAVILY_API_KEY in .env and restart the server."
    if isinstance(exc, UsageLimitExceededError):
        return "Tavily's search limit was reached. Add a free TAVILY_API_KEY to .env, or wait and resume."
    if isinstance(exc, psycopg.OperationalError):
        return "Lost the connection to PostgreSQL. Check that the database is running, then resume."
    return f"Unexpected error ({type(exc).__name__}): {str(exc)[:300]}"
