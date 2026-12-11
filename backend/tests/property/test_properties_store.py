# ruff: noqa: E501
"""Store-backed properties on a real in-memory Relate store per example: 3, 4, 5, 8, 9, 10, 11, 12, 19, 20, 26."""
import asyncio
import json
import tempfile
import threading
from collections import deque
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from blast_radius.app import create_app
from blast_radius.config import Settings
from blast_radius.db.repo import Repository
from blast_radius.db.worker import DbWorker
from blast_radius.fixplan import canonical_json, plan_for_rows
from blast_radius.ingest import pipeline
from blast_radius.ingest.matcher import ranges_from_json, ranges_to_json
from blast_radius.ingest.models import (
    AdvisoryMeta,
    DirectRef,
    ImportMeta,
    ParsedEdge,
    ParsedLockfile,
    ParsedPackage,
    ParseError,
)
from blast_radius.ingest.osv import validate_osv
from blast_radius.versions.ranges import Event, OsvRange, Verdict, evaluate

STORE = settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])
META = AdvisoryMeta(file_name="adv.json", sha256="0" * 64, imported_at="2026-12-11T00:00:00Z")
PKGS = ["p0", "p1", "p2", "p3", "p4"]


def run(coro_fn):
    async def go():
        repo = await Repository.open(":memory:")
        await repo.ensure_schema()
        try:
            return await coro_fn(repo)
        finally:
            await repo.close()

    return asyncio.run(go())


def meta(service: str) -> ImportMeta:
    return ImportMeta(service=service, file_name="package-lock.json", sha256=service * 8, imported_at="2026-12-11T00:00:00Z")


@st.composite
def _lockfile(draw: st.DrawFn) -> ParsedLockfile:
    """An npm-like resolved graph: each package at version 1.0.0 or 2.0.0, cycles allowed."""
    chosen = draw(st.lists(st.sampled_from(PKGS), unique=True, min_size=1, max_size=5))
    ver = {p: draw(st.sampled_from(["1.0.0", "2.0.0"])) for p in chosen}
    edges = draw(st.lists(st.tuples(st.sampled_from(chosen), st.sampled_from(chosen)), max_size=8))
    direct = draw(st.lists(st.sampled_from(chosen), unique=True, min_size=1, max_size=3))
    return ParsedLockfile(
        format="npm-lock",
        ecosystem="npm",
        packages=tuple(ParsedPackage(p, ver[p]) for p in sorted(chosen)),
        direct=tuple(DirectRef(p, ver[p], False) for p in sorted(direct)),
        edges=tuple(sorted({ParsedEdge(a, ver[a], b, ver[b]) for a, b in edges if a != b}, key=lambda e: (e.from_name, e.to_name))),
    )


def _advisory(pkg: str, fixed: str = "2.0.0", adv_id: str = "TEST-1") -> dict:
    return {
        "id": adv_id,
        "modified": "2026-01-01T00:00:00Z",
        "summary": f"synthetic advisory for {pkg}",
        "affected": [{"package": {"ecosystem": "npm", "name": pkg}, "ranges": [{"type": "SEMVER", "events": [{"introduced": "0"}, {"fixed": fixed}]}]}],
    }


def _bfs(lock: ParsedLockfile) -> dict[str, int]:
    """Distance (relationship count) from the Service to every reachable package version key."""
    key = lambda n, v: f"npm:{n}@{v}"  # noqa: E731
    adj: dict[str, list[str]] = {}
    for e in lock.edges:
        adj.setdefault(key(e.from_name, e.from_version), []).append(key(e.to_name, e.to_version))
    dist: dict[str, int] = {}
    queue = deque((key(d.name, d.version), 1) for d in lock.direct)
    while queue:
        k, d = queue.popleft()
        if k in dist:
            continue
        dist[k] = d
        queue.extend((n, d + 1) for n in adj.get(k, []) if n not in dist)
    return dist


# Feature: core-product, Property 3: Invalid lockfiles are rejected with a location and write nothing
@STORE
@given(st.sampled_from(["truncate", "version", "nopackages", "pipline"]))
def test_invalid_lockfiles_rejected_and_write_nothing(kind: str) -> None:
    good = json.dumps({"lockfileVersion": 3, "packages": {"": {"dependencies": {"a": "*"}}, "node_modules/a": {"version": "1.0.0"}}})
    data, fmt = {
        "truncate": (good[: len(good) // 2], "npm"),
        "version": (good.replace('"lockfileVersion": 3', '"lockfileVersion": 7'), "npm"),
        "nopackages": (json.dumps({"lockfileVersion": 3}), "npm"),
        "pipline": ("a==1.0\nthis is not a pin\n", "pip"),
    }[kind]

    async def body(repo: Repository) -> None:
        before = await repo.dump()
        with pytest.raises(ParseError) as err:
            await pipeline.import_lockfile(repo, "svc", fmt, data.encode())
        assert err.value.file_name and err.value.location and err.value.reason
        assert await repo.dump() == before

    run(body)


# Feature: core-product, Property 4: Imports are idempotent
@STORE
@given(_lockfile(), st.sampled_from(PKGS))
def test_imports_are_idempotent(lock: ParsedLockfile, pkg: str) -> None:
    async def body(repo: Repository) -> None:
        await repo.import_advisory(validate_osv(_advisory(pkg)), META)
        await repo.import_lockfile(lock, meta("s"))
        first = await repo.dump()
        await repo.import_lockfile(lock, meta("s"), force=True)
        assert await repo.dump() == first

    run(body)


# Feature: core-product, Property 5: Re-importing a changed lockfile equals a fresh import
@STORE
@given(_lockfile(), _lockfile(), st.sampled_from(PKGS))
def test_replace_equals_fresh(a: ParsedLockfile, b: ParsedLockfile, pkg: str) -> None:
    async def replaced(repo: Repository) -> list[str]:
        await repo.import_advisory(validate_osv(_advisory(pkg)), META)
        await repo.import_lockfile(a, meta("s"))
        await repo.import_lockfile(b, meta("s"), force=True)
        return await repo.dump()

    async def fresh(repo: Repository) -> list[str]:
        await repo.import_advisory(validate_osv(_advisory(pkg)), META)
        await repo.import_lockfile(b, meta("s"))
        return await repo.dump()

    assert run(replaced) == run(fresh)


_event_ver = st.builds(lambda a, b: f"{a}.{b}.0", st.integers(0, 5), st.integers(0, 5))


# Feature: core-product, Property 8: Normalized ranges survive storage
@given(
    st.lists(
        st.builds(
            lambda t, evs: OsvRange(t, tuple(evs)),
            st.sampled_from(["SEMVER", "ECOSYSTEM"]),
            st.lists(st.builds(Event, st.sampled_from(["introduced", "fixed", "last_affected"]), _event_ver), max_size=4),
        ),
        max_size=3,
    )
)
def test_ranges_round_trip(ranges: list[OsvRange]) -> None:
    assert list(ranges_from_json(ranges_to_json(ranges))) == ranges


# Feature: core-product, Property 9: Advisory matching is complete and exact
@STORE
@given(_lockfile(), st.sampled_from(PKGS), st.sampled_from(["1.5.0", "2.0.0", "3.0.0"]), st.booleans())
def test_matching_is_exact_and_order_independent(lock: ParsedLockfile, pkg: str, fixed: str, adv_first: bool) -> None:
    adv = validate_osv(_advisory(pkg, fixed))

    async def body(repo: Repository) -> tuple[set, list[str]]:
        if adv_first:
            await repo.import_advisory(adv, META)
            await repo.import_lockfile(lock, meta("s"))
        else:
            await repo.import_lockfile(lock, meta("s"))
            await repo.import_advisory(adv, META)
        linked = await repo.run(
            lambda c: {r["k"] for r in c.execute("MATCH (:Advisory {id:'TEST-1'})-[:AFFECTS]->(v:PackageVersion) RETURN v.key AS k").fetchall()}
        )
        return linked, await repo.dump()

    linked, dump = run(body)
    reachable = _bfs(lock)
    rng = adv.affected[0].ranges
    want = {k for k in reachable if k.startswith(f"npm:{pkg}@") and evaluate("npm", k.split("@")[1], rng, ())[0] is Verdict.AFFECTED}
    assert linked == want


# Feature: core-product, Property 10: OSV validation skips bad files and keeps good ones
@STORE
@given(st.lists(st.sampled_from(["ok", "no_id", "no_modified", "no_affected"]), min_size=1, max_size=6))
def test_osv_batch_keeps_valid_records(kinds: list[str]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        valid = set()
        for i, kind in enumerate(kinds):
            rec = _advisory("p0", adv_id=f"T-{i}")
            if kind == "ok":
                valid.add(f"T-{i}")
            else:
                rec.pop(kind[3:])
            (Path(tmp) / f"r{i}.json").write_text(json.dumps(rec))

        async def body(repo: Repository):
            report = await pipeline.import_advisories(repo, Path(tmp))
            ids = await repo.run(lambda c: {r["id"] for r in c.execute("MATCH (a:Advisory) RETURN a.id AS id").fetchall()})
            return report, ids

        report, ids = run(body)
    assert ids == valid
    assert len(report.skipped) == len(kinds) - len(valid)
    for entry in report.skipped:
        assert entry["file"].startswith("r") and entry["field"]


@st.composite
def _services(draw: st.DrawFn) -> dict[str, ParsedLockfile]:
    return {f"s{i}": draw(_lockfile()) for i in range(draw(st.integers(1, 3)))}


# Feature: core-product, Property 11: Exposure equals a graph-search oracle
@STORE
@given(_services(), st.sampled_from(PKGS))
def test_exposure_equals_bfs(services: dict[str, ParsedLockfile], pkg: str) -> None:
    async def body(repo: Repository):
        for name, lock in services.items():
            await repo.import_lockfile(lock, meta(name))
        await repo.import_advisory(validate_osv(_advisory(pkg)), META)
        return await repo.exposure_for_advisory("TEST-1"), await repo.service_exposures(None)

    rows, svc_rows = run(body)
    want = {}
    for name, lock in services.items():
        for k, d in _bfs(lock).items():
            if k == f"npm:{pkg}@1.0.0":  # fixed in 2.0.0, so only 1.0.0 is affected
                want[(name, k)] = d
    assert {(r["service"], r["vkey"]): r["len"] for r in rows} == want
    assert {(r["service"], r["vkey"]) for r in svc_rows} == set(want)


# Feature: core-product, Property 12: Returned paths are acyclic and within bounds
@STORE
@given(_lockfile(), st.integers(1, 6), st.integers(1, 5))
def test_all_paths_acyclic_and_bounded(lock: ParsedLockfile, depth: int, limit: int) -> None:
    targets = sorted(_bfs(lock))

    async def body(repo: Repository):
        await repo.import_lockfile(lock, meta("s"))
        return {t: await repo.all_paths("s", t, depth, limit) for t in targets}

    for target, paths in run(body).items():
        assert len(paths) <= limit
        if _bfs(lock)[target] <= depth:
            assert paths, "the shortest path must be found within the depth bound"
        for p in paths:
            nodes = [(n["label"], n["name"], n.get("version")) for n in p["path"]]
            assert len(set(nodes)) == len(nodes)
            assert p["len"] <= depth
            assert nodes[0] == ("Service", "s", None)
            assert f"npm:{nodes[-1][1]}@{nodes[-1][2]}" == target


# Feature: core-product, Property 19: A single-service plan equals the plan over that service's atoms
@STORE
@given(_services(), st.sampled_from(PKGS))
def test_single_service_plan(services: dict[str, ParsedLockfile], pkg: str) -> None:
    async def body(repo: Repository):
        for name, lock in services.items():
            await repo.import_lockfile(lock, meta(name))
        await repo.import_advisory(validate_osv(_advisory(pkg)), META)
        return await repo.service_exposures(None), {s: await repo.service_exposures(s) for s in services}

    all_rows, per = run(body)
    for svc, rows in per.items():
        mine = plan_for_rows(rows, scope=svc)
        assert canonical_json(mine) == canonical_json(plan_for_rows([r for r in all_rows if r["service"] == svc], scope=svc))
        assert all(s["service"] == svc for step in mine["steps"] for s in step["services"])


_search_client: TestClient | None = None


def _client() -> TestClient:
    global _search_client
    if _search_client is None:
        tmp = Path(tempfile.mkdtemp())
        osv = tmp / "osv"
        osv.mkdir()
        for i, word in enumerate(["prototype pollution", "regular expression denial", "path traversal (zip)", 'quote "x"']):
            rec = _advisory(f"pkg{i}", adv_id=f"S-{i}")
            rec["summary"] = word
            (osv / f"{i}.json").write_text(json.dumps(rec))
        from blast_radius.__main__ import main

        store = tmp / "s.rl"
        main(["reset", "--store", str(store)])
        main(["import-advisories", "--store", str(store), "--dir", str(osv)])
        _search_client = TestClient(create_app(Settings(store_path=str(store), static_dir=str(tmp / "no-ui"))))
        _search_client.__enter__()
    return _search_client


# Feature: core-product, Property 20: Search never fails with a server error and orders by score
@settings(max_examples=80, deadline=None)
@given(st.text(min_size=2, max_size=200), st.integers(1, 50))
def test_search_never_500(q: str, limit: int) -> None:
    r = _client().get("/api/search", params={"q": q, "limit": limit})
    assert r.status_code in (200, 422), (q, r.status_code)
    if r.status_code == 200:
        hits = r.json()["hits"]
        assert len(hits) <= limit
        assert [(-h["score"], h["id"]) for h in hits] == sorted((-h["score"], h["id"]) for h in hits)


# Feature: core-product, Property 26: The database worker serializes access and survives failures
@settings(max_examples=15, deadline=None)
@given(st.lists(st.booleans(), min_size=1, max_size=20))
def test_worker_serializes_and_survives(fail_flags: list[bool]) -> None:
    threads: set[int] = set()

    async def go() -> int:
        repo = Repository(DbWorker(":memory:").start())
        try:

            def job(i: int, fail: bool):
                def inner(conn):
                    threads.add(threading.get_ident())
                    conn.execute("CREATE (:Job {i:$i})", {"i": i})
                    if fail:
                        raise RuntimeError("boom")

                return inner

            results = await asyncio.gather(
                *(repo.run(job(i, f), write=True) for i, f in enumerate(fail_flags)), return_exceptions=True
            )
            assert [isinstance(r, RuntimeError) for r in results] == fail_flags
            n = await repo.run(lambda c: c.execute("MATCH (j:Job) RETURN count(j) AS n").single()["n"])
            await repo.run(lambda c: c.execute("RETURN 1 AS one").single())  # still accepts jobs
            return n
        finally:
            await repo.close()

    assert asyncio.run(go()) == fail_flags.count(False)
    assert len(threads) == 1 and threading.get_ident() not in threads
