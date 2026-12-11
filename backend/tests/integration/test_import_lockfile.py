import asyncio
import json

import pytest

from blast_radius.db.repo import Repository
from blast_radius.errors import ApiError
from blast_radius.ingest.models import ParseError
from blast_radius.ingest.pipeline import import_lockfile


def lock(deps: dict[str, str], extra: dict | None = None) -> bytes:
    """A small npm v3 lockfile: root depends on `a`; `a` depends on `b` (and `c` if given)."""
    packages: dict = {
        "": {"name": "root", "dependencies": {"a": "^1"}},
        "node_modules/a": {"version": "1.0.0", "dependencies": deps},
    }
    for name, ver in {"b": "1.0.0", "c": "2.0.0"}.items():
        if name in deps:  # only referenced packages, as in a real lockfile
            packages[f"node_modules/{name}"] = {"version": ver}
    packages.update(extra or {})
    return json.dumps({"lockfileVersion": 3, "packages": packages}).encode()


def scenario(tmp_path, coro):
    async def run():
        repo = await Repository.open(str(tmp_path / "s.rl"))
        try:
            await repo.ensure_schema()
            return await coro(repo)
        finally:
            await repo.close()

    return asyncio.run(run())


def test_reimport_with_and_without_force_leaves_counts_unchanged(tmp_path):
    data = lock({"b": "^1"})

    async def go(repo):
        first = await import_lockfile(repo, "api", "npm", data, imported_at="t1")
        before = await repo.dump()
        again = await import_lockfile(repo, "api", "npm", data, imported_at="t2")
        assert again.unchanged and again.package_versions == first.package_versions
        assert await repo.dump() == before
        forced = await import_lockfile(repo, "api", "npm", data, imported_at="t1", force=True)
        assert not forced.unchanged and forced.package_versions_created == 0
        assert await repo.dump() == before
        return first, await repo.counts()

    first, counts = scenario(tmp_path, go)
    assert (first.package_versions, first.package_versions_created, first.direct_dependencies) == (
        2, 2, 1)
    assert counts.nodes == {"Package": 2, "PackageVersion": 2, "Service": 1}
    assert counts.relationships == {"DEPENDS_ON": 1, "RESOLVES_TO": 2, "USES_VERSION": 1}


def test_changed_lockfile_replaces_only_that_services_edges(tmp_path):
    async def go(repo):
        await import_lockfile(repo, "api", "npm", lock({"b": "^1"}), imported_at="t")
        await import_lockfile(repo, "web", "npm", lock({"b": "^1"}), imported_at="t")
        await import_lockfile(repo, "api", "npm", lock({"c": "^2"}), imported_at="t")
        return await repo.dump()

    dump = [json.loads(x) for x in scenario(tmp_path, go)]
    edges = {
        (r["row"]["via"], r["row"]["f"], r["row"]["g"])
        for r in dump
        if r["kind"] == "REL" and r["row"]["t"] == "DEPENDS_ON"
    }
    assert edges == {
        ("api", "npm:a@1.0.0", "npm:c@2.0.0"),
        ("web", "npm:a@1.0.0", "npm:b@1.0.0"),
    }
    services = {r["row"]["k"]: r["row"] for r in dump if r["kind"] == "Service"}
    assert services["api"]["d"] != services["web"]["d"]


def test_orphaned_package_versions_are_removed(tmp_path):
    async def go(repo):
        await import_lockfile(repo, "api", "npm", lock({"b": "^1"}), imported_at="t")
        await import_lockfile(repo, "api", "npm", lock({}), imported_at="t")
        return await repo.counts()

    counts = scenario(tmp_path, go)
    assert counts.nodes["PackageVersion"] == 1


def test_invalid_lockfile_writes_nothing(tmp_path):
    async def go(repo):
        with pytest.raises(ParseError):
            await import_lockfile(repo, "api", "npm", b"{not json", imported_at="t")
        with pytest.raises(ApiError):
            await import_lockfile(repo, "bad name!", "npm", b"{}")
        return await repo.counts()

    assert scenario(tmp_path, go).total_nodes == 0


def test_npm_and_pip_become_two_services(tmp_path):
    async def go(repo):
        await import_lockfile(repo, "api-web", "npm", lock({"b": "^1"}), imported_at="t")
        await import_lockfile(repo, "api-worker", "pip", b"jinja2==3.1.2\n", imported_at="t")
        return await repo.counts()

    counts = scenario(tmp_path, go)
    assert counts.nodes["Service"] == 2
    assert counts.nodes["PackageVersion"] == 3
