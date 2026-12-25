"""The HTTP API, and the built React app when there is one."""

import asyncio
import json
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import FastAPI, Header, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from pydantic import BaseModel, StringConstraints

from . import report
from .agents import Context
from .config import PROJECT_ROOT, Settings, get_settings
from .db import Database
from .demo import DEMO_TOPIC
from .graph import build_graph
from .llm import build_models
from .runner import RunManager
from .search import build_search

FRONTEND = PROJECT_ROOT / "frontend" / "dist"


class NewRun(BaseModel):
    topic: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
    depth: Literal["quick", "standard", "deep"] = "standard"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        db = Database(settings.database_url)
        await db.open()
        checkpointer = AsyncPostgresSaver(db.pool)
        await checkpointer.setup()
        await db.mark_interrupted()
        # With no key the app still starts, so that the page can explain what is missing.
        ready = settings.demo_mode or bool(settings.openai_api_key)
        manager = None
        if ready:
            context = Context(db=db, models=build_models(settings), search=build_search(settings))
            manager = RunManager(build_graph(checkpointer), checkpointer, context, settings.max_parallel_runs)
        app.state.db, app.state.manager, app.state.checkpointer = db, manager, checkpointer
        yield
        if manager:
            await manager.shutdown()
        await db.close()

    app = FastAPI(title="AI Research Assistant", lifespan=lifespan)

    def get_manager() -> RunManager:
        if app.state.manager is None:
            raise HTTPException(
                409, "No OpenAI key is set. Add OPENAI_API_KEY to .env, or set DEMO_MODE=true, and restart."
            )
        return app.state.manager

    async def get_run_or_404(run_id: UUID) -> dict[str, Any]:
        run = await app.state.db.get_run(run_id)
        if run is None:
            raise HTTPException(404, "There is no such research run.")
        return run

    @app.get("/api/status")
    async def status() -> dict[str, Any]:
        """What is set up. Says whether keys exist, and never what they are."""
        return {
            "ready": app.state.manager is not None,
            "demo": settings.demo_mode,
            "demo_topic": DEMO_TOPIC if settings.demo_mode else None,
            "tavily_key": bool(settings.tavily_api_key),
            "model": settings.openai_model,
            "smart_model": settings.openai_smart_model,
        }

    @app.post("/api/runs", status_code=201)
    async def create_run(body: NewRun) -> dict[str, Any]:
        manager = get_manager()
        # The sample data covers one topic only.
        topic = DEMO_TOPIC if settings.demo_mode else body.topic
        run_id = await app.state.db.create_run(topic, body.depth, settings.demo_mode)
        await manager.start(run_id)
        return {"id": run_id}

    @app.get("/api/runs")
    async def list_runs() -> list[dict[str, Any]]:
        return await app.state.db.list_runs()

    @app.get("/api/runs/{run_id}")
    async def get_run(run_id: UUID) -> dict[str, Any]:
        run = await get_run_or_404(run_id)
        sources = await app.state.db.get_sources(run_id)
        run["sources"] = [
            {**{k: s[k] for k in ("n", "url", "title", "published")}, "read": bool(s["content"])}
            for s in sources.values()
        ]
        return run

    @app.post("/api/runs/{run_id}/resume", status_code=202)
    async def resume_run(run_id: UUID) -> dict[str, str]:
        run = await get_run_or_404(run_id)
        if run["status"] == "done":
            raise HTTPException(409, "This research is already finished.")
        await get_manager().start(run_id)
        return {"status": "queued"}

    @app.post("/api/runs/{run_id}/cancel", status_code=202)
    async def cancel_run(run_id: UUID) -> dict[str, str]:
        await get_run_or_404(run_id)
        await get_manager().cancel(run_id)
        return {"status": "cancelled"}

    @app.delete("/api/runs/{run_id}", status_code=204)
    async def delete_run(run_id: UUID) -> None:
        await get_run_or_404(run_id)
        if app.state.manager:
            await app.state.manager.delete(run_id)
        else:
            await app.state.checkpointer.adelete_thread(str(run_id))
            await app.state.db.delete_run(run_id)

    @app.get("/api/runs/{run_id}/report.md")
    async def download_report(run_id: UUID) -> Response:
        run = await get_run_or_404(run_id)
        if not run["report"]:
            raise HTTPException(409, "This research has no report yet.")
        name = re.sub(r"[^a-z0-9]+", "-", (run["title"] or run["topic"]).lower()).strip("-")[:60]
        return Response(
            report.to_markdown(run),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{name or "report"}.md"'},
        )

    @app.get("/api/runs/{run_id}/events")
    async def stream_events(run_id: UUID, last_event_id: Annotated[int, Header()] = 0) -> StreamingResponse:
        """Server-sent events: everything so far, then new events as they happen.

        Browsers reconnect by themselves and send the last id they saw, so nothing is lost or repeated.
        """
        await get_run_or_404(run_id)
        manager: RunManager | None = app.state.manager

        async def stream() -> AsyncIterator[str]:
            seen = last_event_id
            # Start watching before reading the past, so that no event falls between the two.
            queue = manager.watch(run_id) if manager else None
            try:
                for event in await app.state.db.events_after(run_id, seen):
                    seen = event["id"]
                    yield sse(event)
                while manager and queue and (manager.is_active(run_id) or not queue.empty()):
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=15)
                    except TimeoutError:
                        yield ": still here\n\n"
                        continue
                    if event is None:
                        break
                    if event["id"] > seen:
                        seen = event["id"]
                        yield sse(event)
                yield "event: end\ndata: {}\n\n"
            finally:
                if manager and queue:
                    manager.unwatch(run_id, queue)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    if FRONTEND.is_dir():
        app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
    return app


def sse(event: dict[str, Any]) -> str:
    return f"id: {event['id']}\ndata: {json.dumps(jsonable_encoder(event))}\n\n"
