"""Tests run the real graph against a real PostgreSQL database, with no network and no keys.

Set TEST_DATABASE_URL to an empty database. Its tables are cleared before every test.
"""

import asyncio
import os
import threading
import time
from collections.abc import AsyncIterator, Iterator

import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import demo
from app.agents import Context
from app.config import Settings
from app.db import Database
from app.llm import Models
from app.main import create_app

DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://research:research@localhost:5432/research_test"
)


@pytest.fixture(autouse=True)
def no_demo_delay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(demo, "DELAY", 0)


@pytest.fixture
async def db() -> AsyncIterator[Database]:
    database = Database(DATABASE_URL)
    await database.open()
    async with database.pool.connection() as conn:
        await conn.execute("TRUNCATE runs CASCADE")
    yield database
    await database.close()


@pytest.fixture
def context(db: Database) -> Context:
    model = demo.DemoChatModel()
    return Context(db=db, models=Models(fast=model, smart=model), search=demo.DemoSearch())


def make_settings(**values) -> Settings:
    defaults = {"database_url": DATABASE_URL, "openai_api_key": "", "tavily_api_key": "", "demo_mode": False}
    return Settings(_env_file=None, **{**defaults, **values})


@pytest.fixture
def client() -> Iterator[TestClient]:
    async def clear() -> None:
        database = Database(DATABASE_URL)
        await database.open()
        async with database.pool.connection() as conn:
            await conn.execute("TRUNCATE runs CASCADE")
        await database.close()

    asyncio.run(clear())
    with TestClient(create_app(make_settings(demo_mode=True))) as test_client:
        yield test_client


def wait_until_stopped(client: TestClient, run_id: str, timeout: float = 30) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        run = client.get(f"/api/runs/{run_id}").json()
        if run["status"] not in ("queued", "running"):
            return run
        time.sleep(0.05)
    raise AssertionError(f"The run did not stop within {timeout} seconds")


@pytest.fixture
def serve() -> Iterator:
    """Runs a FastAPI app on a real local port and returns its address."""
    servers = []

    def start(app: FastAPI) -> str:
        server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        while not server.started:
            time.sleep(0.01)
        servers.append((server, thread))
        return f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"

    yield start
    for server, thread in servers:
        server.should_exit = True
        thread.join(timeout=5)
