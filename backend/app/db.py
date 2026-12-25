"""All PostgreSQL access. LangGraph's checkpointer shares the same connection pool."""

from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from .textutil import keywords

# Words that say "write me a report" rather than what the report is about.
_GENERIC = frozenset(
    "advance advances analysis current detailed development developments explain future impact latest "
    "new news overview recent report research review state study summary today topic trend trends".split()
)
_JSON_COLUMNS = {"plan", "claims", "review", "notes", "usage"}
_COLUMNS = _JSON_COLUMNS | {"status", "title", "report", "error", "finished_at"}


class Database:
    def __init__(self, url: str):
        self.pool = AsyncConnectionPool(
            url,
            min_size=1,
            max_size=10,
            open=False,
            check=AsyncConnectionPool.check_connection,
            # The three settings LangGraph's PostgreSQL checkpointer needs.
            kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        )

    async def open(self) -> None:
        await self.pool.open(wait=True, timeout=30)
        async with self.pool.connection() as conn:
            schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
            await conn.execute(schema, prepare=False)  # several statements cannot be prepared as one

    async def close(self) -> None:
        await self.pool.close()

    async def _all(self, query: str, params: Any = None) -> list[dict[str, Any]]:
        async with self.pool.connection() as conn:
            return await (await conn.execute(query, params)).fetchall()

    async def _one(self, query: str, params: Any = None) -> dict[str, Any] | None:
        async with self.pool.connection() as conn:
            return await (await conn.execute(query, params)).fetchone()

    async def _run(self, query: str, params: Any = None) -> int:
        async with self.pool.connection() as conn:
            return (await conn.execute(query, params)).rowcount

    # --- runs ---------------------------------------------------------------------------------

    async def create_run(self, topic: str, depth: str, demo: bool) -> UUID:
        run_id = uuid4()
        await self._run(
            "INSERT INTO runs (id, topic, depth, demo) VALUES (%s, %s, %s, %s)",
            (run_id, topic, depth, demo),
        )
        return run_id

    async def update_run(self, run_id: UUID | str, **values: Any) -> None:
        unknown = values.keys() - _COLUMNS
        if unknown:
            raise ValueError(f"Not columns that can be updated: {unknown}")
        params = {k: Jsonb(v) if k in _JSON_COLUMNS else v for k, v in values.items()}
        # Column names come from the fixed set above, never from input.
        assignments = ", ".join(f"{name} = %({name})s" for name in values)
        await self._run(f"UPDATE runs SET {assignments} WHERE id = %(id)s", {**params, "id": run_id})

    async def get_run(self, run_id: UUID) -> dict[str, Any] | None:
        return await self._one("SELECT * FROM runs WHERE id = %s", (run_id,))

    async def list_runs(self, limit: int = 100) -> list[dict[str, Any]]:
        return await self._all(
            "SELECT id, topic, title, depth, status, demo, created_at, finished_at "
            "FROM runs ORDER BY created_at DESC LIMIT %s",
            (limit,),
        )

    async def delete_run(self, run_id: UUID) -> bool:
        return await self._run("DELETE FROM runs WHERE id = %s", (run_id,)) > 0

    async def mark_interrupted(self) -> int:
        """Called at startup: anything still marked as running was cut off by a crash or restart."""
        return await self._run(
            "UPDATE runs SET status = 'interrupted', "
            "error = 'The server stopped during this run. Resume it to carry on from the last saved step.' "
            "WHERE status IN ('queued', 'running')"
        )

    # --- events -------------------------------------------------------------------------------

    async def add_event(
        self, run_id: UUID, agent: str, kind: str, message: str, data: dict[str, Any]
    ) -> dict[str, Any]:
        row = await self._one(
            "INSERT INTO events (run_id, agent, kind, message, data) VALUES (%s, %s, %s, %s, %s) "
            "RETURNING id, agent, kind, message, data, created_at",
            (run_id, agent, kind, message, Jsonb(data)),
        )
        assert row is not None
        return row

    async def events_after(self, run_id: UUID, after: int) -> list[dict[str, Any]]:
        return await self._all(
            "SELECT id, agent, kind, message, data, created_at FROM events "
            "WHERE run_id = %s AND id > %s ORDER BY id",
            (run_id, after),
        )

    # --- sources ------------------------------------------------------------------------------

    async def add_source(self, run_id: str, url: str, title: str, published: str | None, snippet: str) -> int:
        """Saves a search result and returns its number. The same page always keeps one number."""
        async with self.pool.connection() as conn, conn.transaction():
            # Researchers run in parallel, so numbering is serialised per run.
            await conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (run_id,))
            cursor = await conn.execute(
                "UPDATE sources SET snippet = CASE WHEN position(%(new)s IN snippet) > 0 THEN snippet "
                "ELSE snippet || E'\\n\\n' || %(new)s END "
                "WHERE run_id = %(run)s AND url = %(url)s RETURNING n",
                {"new": snippet, "run": run_id, "url": url},
            )
            row = await cursor.fetchone()
            if row is None:
                cursor = await conn.execute(
                    "INSERT INTO sources (run_id, n, url, title, published, snippet) "
                    "SELECT %(run)s, coalesce(max(n), 0) + 1, %(url)s, %(title)s, %(published)s, %(snippet)s "
                    "FROM sources WHERE run_id = %(run)s RETURNING n",
                    {"run": run_id, "url": url, "title": title, "published": published, "snippet": snippet},
                )
                row = await cursor.fetchone()
        assert row is not None
        return row["n"]

    async def set_source_content(self, run_id: str, n: int, content: str) -> None:
        await self._run("UPDATE sources SET content = %s WHERE run_id = %s AND n = %s", (content, run_id, n))

    async def get_sources(self, run_id: UUID | str, numbers: list[int] | None = None) -> dict[int, dict]:
        rows = await self._all(
            "SELECT n, url, title, published, snippet, content FROM sources "
            "WHERE run_id = %(run)s AND (%(all)s OR n = ANY(%(numbers)s::int[])) ORDER BY n",
            {"run": run_id, "all": numbers is None, "numbers": numbers or []},
        )
        return {row["n"]: row for row in rows}

    # --- long-term memory ---------------------------------------------------------------------

    async def remember(self, run_id: str, topic: str, summary: str, facts: list[str]) -> None:
        await self._run(
            "INSERT INTO memories (run_id, topic, summary, facts) VALUES (%s, %s, %s, %s) "
            "ON CONFLICT (run_id) DO UPDATE SET topic = excluded.topic, summary = excluded.summary, "
            "facts = excluded.facts, created_at = now()",
            (run_id, topic, summary, Jsonb(facts)),
        )

    async def recall(self, run_id: str, topic: str, limit: int = 3) -> list[dict[str, Any]]:
        """Finds earlier research that shares at least half of this topic's meaningful words."""
        words = sorted(keywords(topic) - _GENERIC)
        if not words:
            return []
        rows = await self._all(
            """
            WITH wanted AS (
                SELECT tsvector_to_array(to_tsvector('english', %(words)s)) AS terms
            ), scored AS (
                SELECT m.*, cardinality(wanted.terms) AS total,
                       (SELECT count(*) FROM unnest(wanted.terms) AS t
                        WHERE t = ANY (tsvector_to_array(m.search))) AS hits
                FROM memories m, wanted
                WHERE m.run_id <> %(run)s
                  AND m.search @@ websearch_to_tsquery('english', %(any)s)
            )
            SELECT topic, summary, facts, created_at FROM scored
            WHERE hits * 2 >= total ORDER BY hits DESC, created_at DESC LIMIT %(limit)s
            """,
            {"words": " ".join(words), "any": " or ".join(words), "run": run_id, "limit": limit},
        )
        return [{**row, "created_at": row["created_at"].date().isoformat()} for row in rows]
