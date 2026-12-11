"""Async repository over the single-thread ``DbWorker`` (Requirements 14.2, 14.3).

Every method submits one job to the worker and awaits its future, so the event
loop is never blocked. Cypher text comes only from ``db/cypher.py`` and every
value is a bound parameter.
"""
import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, TypeVar

from blast_radius.db.cypher import COUNT_NODES, COUNT_RELATIONSHIPS, RESET_STORE
from blast_radius.db.dump import canonical_dump
from blast_radius.db.schema import ensure_schema
from blast_radius.db.worker import DbWorker

T = TypeVar("T")


@dataclass(frozen=True)
class StoreCounts:
    """Node counts by label and relationship counts by type."""

    nodes: dict[str, int] = field(default_factory=dict)
    relationships: dict[str, int] = field(default_factory=dict)

    @property
    def total_nodes(self) -> int:
        return sum(self.nodes.values())

    @property
    def total_relationships(self) -> int:
        return sum(self.relationships.values())


class Repository:
    """One method per graph operation; each runs as one job on the DB thread."""

    def __init__(self, worker: DbWorker) -> None:
        self._worker = worker

    @classmethod
    async def open(cls, path: str, *, read_only: bool = False) -> "Repository":
        """Start a worker on a thread (so the loop is not blocked) and wrap it."""
        worker = DbWorker(path, read_only=read_only)
        await asyncio.to_thread(worker.start)
        return cls(worker)

    @property
    def worker(self) -> DbWorker:
        return self._worker

    async def run(
        self,
        fn: Callable[[Any], T],
        *,
        write: bool = False,
        timeout: float | None = None,
    ) -> T:
        """Run ``fn(conn)`` on the DB thread and await the result."""
        future = self._worker.submit(fn, write=write, timeout=timeout)
        return await asyncio.wrap_future(future)

    async def ensure_schema(self) -> None:
        await self.run(ensure_schema, write=True)

    async def counts(self) -> StoreCounts:
        def job(conn: Any) -> StoreCounts:
            cur = conn.cursor()
            cur.execute(COUNT_NODES)
            nodes = {row["label"]: row["c"] for row in cur.fetchall()}
            cur.execute(COUNT_RELATIONSHIPS)
            rels = {row["t"]: row["c"] for row in cur.fetchall()}
            return StoreCounts(nodes=nodes, relationships=rels)

        return await self.run(job)

    async def dump(self) -> list[str]:
        return await self.run(canonical_dump)

    async def reset_store_contents(self) -> None:
        """Delete every node and relationship. Used by tests only."""

        def job(conn: Any) -> None:
            conn.cursor().execute(RESET_STORE)

        await self.run(job, write=True)

    async def close(self) -> None:
        """Close the connection and stop the DB thread (5 s join in the worker)."""
        await asyncio.to_thread(self._worker.shutdown)
