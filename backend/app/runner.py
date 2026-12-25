"""Runs the graph in the background, saves its progress and streams it to anyone watching."""

import asyncio
import logging
from contextlib import suppress
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from langchain_core.callbacks import UsageMetadataCallbackHandler
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph.state import CompiledStateGraph

from .agents import Context
from .errors import DeadEnd, explain

log = logging.getLogger(__name__)


class RunManager:
    def __init__(
        self, graph: CompiledStateGraph, checkpointer: AsyncPostgresSaver, context: Context, parallel: int
    ):
        self.graph = graph
        self.checkpointer = checkpointer
        self.context = context
        self.db = context.db
        self._slots = asyncio.Semaphore(parallel)
        self._tasks: dict[UUID, asyncio.Task[None]] = {}
        self._watchers: dict[UUID, set[asyncio.Queue]] = {}
        self._cancelled_by_user: set[UUID] = set()

    def is_active(self, run_id: UUID) -> bool:
        return run_id in self._tasks

    async def start(self, run_id: UUID) -> None:
        """Starts a run, or carries on from its last checkpoint if it has one."""
        if self.is_active(run_id):
            return
        await self.db.update_run(run_id, status="queued", error=None, finished_at=None)
        if not self.is_active(run_id):  # a second request may have started it during the update
            self._tasks[run_id] = asyncio.create_task(self._run(run_id), name=f"run-{run_id}")

    async def cancel(self, run_id: UUID) -> None:
        if task := self._tasks.get(run_id):
            self._cancelled_by_user.add(run_id)
            task.cancel()
            await asyncio.wait([task])

    async def delete(self, run_id: UUID) -> bool:
        await self.cancel(run_id)
        await self.checkpointer.adelete_thread(str(run_id))
        return await self.db.delete_run(run_id)

    async def shutdown(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    # --- watching -----------------------------------------------------------------------------

    def watch(self, run_id: UUID) -> asyncio.Queue:
        """Returns a queue of new events. A None on the queue means the run has stopped."""
        queue: asyncio.Queue = asyncio.Queue()
        self._watchers.setdefault(run_id, set()).add(queue)
        return queue

    def unwatch(self, run_id: UUID, queue: asyncio.Queue) -> None:
        watchers = self._watchers.get(run_id, set())
        watchers.discard(queue)
        if not watchers:
            self._watchers.pop(run_id, None)

    def _broadcast(self, run_id: UUID, item: dict[str, Any] | None) -> None:
        for queue in self._watchers.get(run_id, ()):
            queue.put_nowait(item)

    async def _publish(
        self, run_id: UUID, agent: str, kind: str, message: str, data: dict[str, Any] | None = None
    ) -> None:
        self._broadcast(run_id, await self.db.add_event(run_id, agent, kind, message, data or {}))

    # --- running ------------------------------------------------------------------------------

    async def _run(self, run_id: UUID) -> None:
        usage = UsageMetadataCallbackHandler()
        status, error = "failed", None
        try:
            async with self._slots:
                await self.db.update_run(run_id, status="running")
                await self._stream(run_id, usage)
            status = "done"
        except asyncio.CancelledError:
            # Not re-raised: this is the top of the task, and the outcome still has to be saved.
            if run_id in self._cancelled_by_user:
                status, error = "cancelled", "You stopped this run. Resume it to carry on."
            else:
                status, error = "interrupted", "The server stopped during this run. Resume it to carry on."
        except Exception as exc:
            log.exception("Run %s failed", run_id)
            error = explain(exc)
            if isinstance(exc, DeadEnd):
                # Resuming here would fail the same way, so clear the checkpoints and start over.
                with suppress(Exception):
                    await self.checkpointer.adelete_thread(str(run_id))
        try:
            await self._save_outcome(run_id, status, error, usage)
        except Exception:
            log.exception("Could not save the outcome of run %s", run_id)
        finally:
            self._cancelled_by_user.discard(run_id)
            self._tasks.pop(run_id, None)
            self._broadcast(run_id, None)

    async def _stream(self, run_id: UUID, usage: UsageMetadataCallbackHandler) -> None:
        config = {
            "configurable": {"thread_id": str(run_id)},
            "callbacks": [usage],
            "recursion_limit": 60,
            "max_concurrency": 6,
        }
        snapshot = await self.graph.aget_state(config)
        if snapshot.values:
            graph_input = None  # tells LangGraph to continue from the saved state
            await self._publish(run_id, "system", "info", "Carrying on from the last saved step")
        else:
            run = await self.db.get_run(run_id)
            graph_input = {
                "run_id": str(run_id),
                "topic": run["topic"],
                "depth": run["depth"],
                "today": datetime.now(UTC).strftime("%d %B %Y"),
            }
        # durability="sync" writes each checkpoint before the next step starts, so a crash loses
        # at most the step in progress.
        async for event in self.graph.astream(
            graph_input, config, context=self.context, stream_mode="custom", durability="sync"
        ):
            await self._publish(run_id, event["agent"], event["kind"], event["message"], event["data"])

    async def _save_outcome(
        self, run_id: UUID, status: str, error: str | None, usage: UsageMetadataCallbackHandler
    ) -> None:
        run = await self.db.get_run(run_id)
        if run is None:
            return
        totals: dict[str, dict[str, int]] = run["usage"]  # a resumed run adds to what it used before
        for model, used in usage.usage_metadata.items():
            total = totals.setdefault(model, {"input_tokens": 0, "output_tokens": 0})
            for key in total:
                total[key] += used[key]
        await self.db.update_run(
            run_id, status=status, error=error, usage=totals, finished_at=datetime.now(UTC)
        )
        message = "Report ready" if status == "done" else error or status
        await self._publish(run_id, "system", status, message)
