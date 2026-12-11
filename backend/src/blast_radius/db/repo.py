"""Async repository over the single-thread ``DbWorker`` (Requirements 14.2, 14.3).

Every method submits one job to the worker and awaits its future, so the event
loop is never blocked. Cypher text comes only from ``db/cypher.py`` and every
value is a bound parameter.
"""
import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, TypeVar

import relate

from blast_radius.db.cypher import (
    ADVISORIES_FOR_PACKAGE,
    ADVISORIES_FOR_PACKAGES,
    ADVISORY_FIXED_VERSIONS,
    COUNT_NODES,
    COUNT_RELATIONSHIPS,
    DELETE_ADVISORY_AFFECTS,
    DELETE_DEPENDS_ON,
    DELETE_ORPHAN_PACKAGES,
    DELETE_ORPHAN_PVS,
    DELETE_USES_VERSION,
    EXISTING_PV_KEYS,
    EXPOSURE_FOR_ADVISORY,
    GET_ADVISORY,
    GET_SERVICE,
    INSTALLED_VERSIONS,
    LINK_AFFECTED_VERSIONS,
    LIST_ADVISORIES,
    LIST_SERVICES,
    MAX_PATH_DEPTH,
    PACKAGE_BY_KEY,
    PATH_QUERIES,
    RESET_STORE,
    SEARCH_ADVISORIES,
    SEARCH_PACKAGES,
    SERVICE_EDGES,
    SERVICE_EXPOSURES,
    SERVICE_PROVENANCE,
    UPSERT_ADVISORY,
    UPSERT_ADVISORY_PACKAGES,
    UPSERT_DIRECT,
    UPSERT_EDGES,
    UPSERT_GATE_ADVISORY,
    UPSERT_PACKAGE_VERSIONS,
    UPSERT_SERVICE,
)
from blast_radius.db.dump import canonical_dump
from blast_radius.db.schema import ensure_schema
from blast_radius.db.worker import DbWorker
from blast_radius.errors import ApiError
from blast_radius.ingest.matcher import match_versions, ranges_from_json, ranges_to_json
from blast_radius.ingest.models import (
    AdvisoryImportResult,
    AdvisoryMeta,
    ImportMeta,
    ImportResult,
    ParsedLockfile,
)
from blast_radius.ingest.osv import OsvAdvisory
from blast_radius.versions.ranges import AdvisoryRule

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


def _match_lockfile_versions(
    cur: Any, versions_by_pkey: dict[str, list[str]]
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Q-I7: evaluate stored advisories against a lockfile's versions (import-order independent).

    Returns (link rows for Q-I8b, unmatched reports with reasons).
    """
    pkeys = sorted(versions_by_pkey)
    link_rows: list[dict[str, str]] = []
    unmatched: list[dict[str, str]] = []
    for i in range(0, len(pkeys), BATCH_SIZE):
        cur.execute(ADVISORIES_FOR_PACKAGES, {"pkeys": pkeys[i : i + BATCH_SIZE]})
        for row in cur.fetchall():
            rule = AdvisoryRule(
                ranges=ranges_from_json(row["ranges"]), versions=tuple(row["versions"] or ())
            )
            outcome = match_versions(row["eco"], rule, versions_by_pkey[row["pkey"]])
            link_rows.extend(
                {"id": row["id"], "vkey": f"{row['pkey']}@{v}"} for v in outcome.matched
            )
            unmatched.extend(
                {"advisory": row["id"], "package": row["pkey"], "version": v, "reason": why}
                for v, why in outcome.unmatched
            )
    link_rows.sort(key=lambda r: (r["id"], r["vkey"]))
    unmatched.sort(key=lambda r: (r["advisory"], r["package"], r["version"]))
    return link_rows, unmatched


class Repository:
    """One method per graph operation; each runs as one job on the DB thread."""

    def __init__(self, worker: DbWorker) -> None:
        self._worker = worker
        # Q-R3 results keyed by service (None = all). Cleared on every write job, so a cached
        # value is always the result of the same query on the current store contents.
        self._exposure_cache: dict[str | None, list[dict[str, Any]]] = {}
        self._exposure_lock = asyncio.Lock()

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
        if write:
            self._exposure_cache.clear()
        future = self._worker.submit(fn, write=write, timeout=timeout)
        try:
            return await asyncio.wrap_future(future)
        finally:
            if write:
                self._exposure_cache.clear()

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
            cur.execute(DELETE_ORPHAN_PACKAGES)
            versions_by_pkey: dict[str, list[str]] = {}
            for r in pv_rows:
                versions_by_pkey.setdefault(r["pkey"], []).append(r["ver"])
            link_rows, unmatched = _match_lockfile_versions(cur, versions_by_pkey)
            for batch in batches(link_rows):
                cur.execute(LINK_AFFECTED_VERSIONS, {"rows": batch})
            return ImportResult(
                service=svc,
                sha256=meta.sha256,
                unchanged=False,
                package_versions=len(pv_rows),
                package_versions_created=created,
                direct_dependencies=len(direct_rows),
                advisory_matches=len(link_rows),
                unmatched=tuple(unmatched),
            )

        return await self.run(job, write=True)

    async def import_advisory(self, adv: OsvAdvisory, meta: AdvisoryMeta) -> AdvisoryImportResult:
        """Upsert one Advisory and match it to installed versions in one transaction.

        Stale ``AFFECTS`` edges are dropped first so a changed record is re-matched from
        scratch (Requirements 4.2, 4.3, 4.6, 4.8, 4.9).
        """
        pkg_rows = [
            {
                "pkey": f"{a.ecosystem}:{a.name}", "eco": a.ecosystem, "name": a.name,
                "ranges": ranges_to_json(a.ranges), "versions": list(a.versions),
                "fixed": list(a.fixed),
            }
            for a in adv.affected
        ]

        def job(conn: Any) -> AdvisoryImportResult:
            cur = conn.cursor()
            cur.execute(
                UPSERT_ADVISORY,
                {
                    "id": adv.id, "summary": adv.summary, "severity": adv.severity,
                    "published": adv.published, "modified": adv.modified,
                    "aliases": list(adv.aliases), "file": meta.file_name,
                    "sha": meta.sha256, "ts": meta.imported_at,
                },
            )
            cur.execute(DELETE_ADVISORY_AFFECTS, {"id": adv.id})
            cur.execute(UPSERT_ADVISORY_PACKAGES, {"id": adv.id, "rows": pkg_rows})
            link_rows: list[dict[str, str]] = []
            unmatched: list[dict[str, str]] = []
            for a, row in zip(adv.affected, pkg_rows, strict=True):
                cur.execute(INSTALLED_VERSIONS, {"pkey": row["pkey"]})
                installed = [r["version"] for r in cur.fetchall()]
                outcome = match_versions(
                    a.ecosystem, AdvisoryRule(ranges=a.ranges, versions=a.versions), installed
                )
                link_rows.extend(
                    {"id": adv.id, "vkey": f"{row['pkey']}@{v}"} for v in outcome.matched
                )
                unmatched.extend(
                    {"advisory": adv.id, "package": row["pkey"], "version": v, "reason": why}
                    for v, why in outcome.unmatched
                )
            for i in range(0, len(link_rows), BATCH_SIZE):
                cur.execute(LINK_AFFECTED_VERSIONS, {"rows": link_rows[i : i + BATCH_SIZE]})
            return AdvisoryImportResult(
                id=adv.id,
                packages=len(pkg_rows),
                matched=len(link_rows),
                unmatched=tuple(unmatched),
                git_ranges_ignored=adv.git_ranges_ignored,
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

    async def list_services(self) -> list[dict[str, Any]]:
        """Q-R6: every Service with provenance and counts, ordered by name."""
        return await self._rows(LIST_SERVICES, {})

    async def get_service(self, name: str) -> dict[str, Any] | None:
        rows = await self._rows(GET_SERVICE, {"svc": name})
        return rows[0] if rows else None

    async def get_advisory(self, advisory_id: str) -> dict[str, Any] | None:
        rows = await self._rows(GET_ADVISORY, {"id": advisory_id})
        return rows[0] if rows else None

    async def list_advisories(self, limit: int, offset: int = 0) -> list[dict[str, Any]]:
        """Q-R6: Advisories ordered by id. ``exposed_only`` filtering is done by the caller
        from ``service_exposures`` (design: no extra Cypher)."""
        return await self._rows(LIST_ADVISORIES, {"lim": limit, "offset": offset})

    async def package_exists(self, eco: str, name: str) -> bool:
        return bool(await self._rows(PACKAGE_BY_KEY, {"pkey": f"{eco}:{name}"}))

    async def advisories_for_package(self, eco: str, name: str) -> list[str]:
        """Q-R4: ids of Advisories with an AFFECTS edge to the Package, sorted."""
        rows = await self._rows(ADVISORIES_FOR_PACKAGE, {"pkey": f"{eco}:{name}"})
        return [r["id"] for r in rows]

    async def all_paths(
        self, service: str, vkey: str, max_depth: int, limit: int,
        *, timeout: float | None = None,
    ) -> list[dict[str, Any]]:
        """Q-R2: acyclic paths from a Service to one PackageVersion over that Service's own
        edges, shortest first, at most ``limit`` rows (Requirements 7.2, 7.4, 7.8)."""
        if max_depth not in PATH_QUERIES:
            raise ValueError(f"max_depth must be between 1 and {MAX_PATH_DEPTH}")
        return await self._rows(
            PATH_QUERIES[max_depth],
            {"svc": service, "vkey": vkey, "lim": limit},
            timeout=timeout,
        )

    async def service_exposures(
        self, service: str | None = None, *, timeout: float | None = None
    ) -> list[dict[str, Any]]:
        """Q-R3: one row per (service, advisory, affected version) with its shortest path.

        Concurrent callers share one execution; rows are copied so callers cannot mutate the cache.
        """
        async with self._exposure_lock:
            if service not in self._exposure_cache:
                self._exposure_cache[service] = await self._rows(
                    SERVICE_EXPOSURES, {"svc": service}, timeout=timeout
                )
            rows = self._exposure_cache[service]
        return [dict(r) for r in rows]

    async def service_edges(self, service: str) -> list[dict[str, Any]]:
        """Q-R7: the dependency edges a service's lockfile produced (``via`` = service)."""
        return await self._rows(SERVICE_EDGES, {"svc": service})

    async def search(self, q: str, limit: int) -> list[dict[str, Any]]:
        """Q-R5: advisory and package full-text hits merged by score, then id.

        ``q`` must already be sanitized by the caller; it is passed as a bound parameter.
        """
        def job(conn: Any) -> list[dict[str, Any]]:
            cur = conn.cursor()
            hits: list[dict[str, Any]] = []
            cur.execute(SEARCH_ADVISORIES, {"q": q, "lim": limit})
            hits.extend(
                {"kind": "advisory", "id": r["id"], "summary": r["summary"], "score": r["s"]}
                for r in cur.fetchall()
            )
            cur.execute(SEARCH_PACKAGES, {"q": q, "lim": limit})
            hits.extend(
                {"kind": "package", "id": f"{r['eco']}:{r['name']}", "eco": r["eco"],
                 "name": r["name"], "score": r["s"]}
                for r in cur.fetchall()
            )
            hits.sort(key=lambda h: (-h["score"], h["id"]))
            return hits[:limit]

        try:
            return await self.run(job)
        except relate.ProgrammingError as exc:
            raise ApiError(
                "validation_error",
                422,
                "The request is invalid",
                [{"field": "q", "message": "malformed full-text query"}],
            ) from exc

    async def advisory_fixed_versions(self, advisory_id: str) -> list[dict[str, Any]]:
        """Q-R4: ``eco``, ``name`` and ``fixed`` of every Package the Advisory affects."""
        return await self._rows(ADVISORY_FIXED_VERSIONS, {"id": advisory_id})

    async def _rows(
        self, statement: str, params: dict[str, Any], *, timeout: float | None = None
    ) -> list[dict[str, Any]]:
        def job(conn: Any) -> list[dict[str, Any]]:
            cur = conn.cursor()
            cur.execute(statement, params)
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
