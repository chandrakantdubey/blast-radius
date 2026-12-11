"""Async repository over the single-thread ``DbWorker`` (Requirements 14.2, 14.3).

Every method submits one job to the worker and awaits its future, so the event
loop is never blocked. Cypher text comes only from ``db/cypher.py`` and every
value is a bound parameter.
"""
import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, TypeVar

from blast_radius.db.cypher import (
    COUNT_NODES,
    COUNT_RELATIONSHIPS,
    DELETE_DEPENDS_ON,
    DELETE_ORPHAN_PVS,
    DELETE_USES_VERSION,
    EXISTING_PV_KEYS,
    EXPOSURE_FOR_ADVISORY,
    RESET_STORE,
    SERVICE_PROVENANCE,
    UPSERT_DIRECT,
    UPSERT_EDGES,
    UPSERT_GATE_ADVISORY,
    UPSERT_PACKAGE_VERSIONS,
    UPSERT_SERVICE,
)
from blast_radius.db.dump import canonical_dump
from blast_radius.db.schema import ensure_schema
from blast_radius.db.worker import DbWorker
from blast_radius.ingest.models import ImportMeta, ImportResult, ParsedLockfile

BATCH_SIZE = 500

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

    async def import_lockfile(
        self, parsed: ParsedLockfile, meta: ImportMeta, force: bool = False
    ) -> ImportResult:
        """Replace the Service's dependency subgraph in one transaction (Requirements 1.4 to 1.6).

        Any exception rolls the whole job back, so a failed import writes nothing.
        """
        eco = parsed.ecosystem
        svc = meta.service

        def pkey(name: str) -> str:
            return f"{eco}:{name}"

        def vkey(name: str, version: str) -> str:
            return f"{eco}:{name}@{version}"

        pv_rows = [
            {"pkey": pkey(p.name), "vkey": vkey(p.name, p.version), "eco": eco,
             "name": p.name, "ver": p.version}
            for p in sorted(set(parsed.packages), key=lambda p: (p.name, p.version))
        ]
        direct_rows = [
            {"vkey": vkey(d.name, d.version), "dev": d.dev}
            for d in sorted(set(parsed.direct), key=lambda d: (d.name, d.version, d.dev))
        ]
        edge_rows = [
            {"from_key": vkey(e.from_name, e.from_version), "to_key": vkey(e.to_name, e.to_version)}
            for e in sorted(
                set(parsed.edges),
                key=lambda e: (e.from_name, e.from_version, e.to_name, e.to_version),
            )
        ]

        def batches(rows: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
            return [rows[i : i + BATCH_SIZE] for i in range(0, len(rows), BATCH_SIZE)]

        def job(conn: Any) -> ImportResult:
            cur = conn.cursor()
            cur.execute(SERVICE_PROVENANCE, {"svc": svc})
            existing = cur.fetchall()
            if (
                existing
                and not force
                and existing[0]["sha256"] == meta.sha256
                and existing[0]["format"] == parsed.format
            ):
                return ImportResult(
                    service=svc,
                    sha256=meta.sha256,
                    unchanged=True,
                    package_versions=existing[0]["pv_count"] or 0,
                    package_versions_created=0,
                    direct_dependencies=existing[0]["direct_count"] or 0,
                )
            cur.execute(DELETE_DEPENDS_ON, {"svc": svc})
            cur.execute(DELETE_USES_VERSION, {"svc": svc})
            cur.execute(
                UPSERT_SERVICE,
                {
                    "svc": svc, "fmt": parsed.format, "eco": eco, "file": meta.file_name,
                    "sha": meta.sha256, "ts": meta.imported_at,
                    "pv_count": len(pv_rows), "direct_count": len(direct_rows),
                },
            )
            created = 0
            for batch in batches(pv_rows):
                cur.execute(EXISTING_PV_KEYS, {"keys": [r["vkey"] for r in batch]})
                created += len(batch) - len(cur.fetchall())
                cur.execute(UPSERT_PACKAGE_VERSIONS, {"rows": batch})
            for batch in batches(direct_rows):
                cur.execute(UPSERT_DIRECT, {"svc": svc, "rows": batch})
            for batch in batches(edge_rows):
                cur.execute(UPSERT_EDGES, {"svc": svc, "rows": batch})
            cur.execute(DELETE_ORPHAN_PVS)
            return ImportResult(
                service=svc,
                sha256=meta.sha256,
                unchanged=False,
                package_versions=len(pv_rows),
                package_versions_created=created,
                direct_dependencies=len(direct_rows),
            )

        return await self.run(job, write=True)

    async def attach_gate_advisory(
        self, advisory_id: str, summary: str, version_keys: list[str]
    ) -> None:
        """Create a test Advisory with AFFECTS edges to the given PackageVersion keys.

        Used only by the benchmark gate script (Requirement 7.7).
        """

        def job(conn: Any) -> None:
            conn.cursor().execute(
                UPSERT_GATE_ADVISORY,
                {"id": advisory_id, "summary": summary, "keys": version_keys},
            )

        await self.run(job, write=True)

    async def exposure_for_advisory(
        self, advisory_id: str, maxlen: int = 13, *, timeout: float | None = None
    ) -> list[dict[str, Any]]:
        """Q-R1: shortest path per (service, affected version) (Requirements 7.1, 7.4).

        Each row has ``service``, ``vkey``, ``eco``, ``name``, ``version``, ``len`` and ``path``
        (a list of node maps, Service first). Paths use only edges owned by that service.
        """

        def job(conn: Any) -> list[dict[str, Any]]:
            cur = conn.cursor()
            cur.execute(EXPOSURE_FOR_ADVISORY, {"id": advisory_id, "maxlen": maxlen})
            return [dict(row) for row in cur.fetchall()]

        return await self.run(job, timeout=timeout)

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
