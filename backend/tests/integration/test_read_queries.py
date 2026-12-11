"""Read queries of the repository on a hand-built graph in a real Relate store."""
import asyncio
from typing import Any

import pytest

from blast_radius.db.repo import Repository

PV = "CREATE (:PackageVersion {{key:'npm:{n}@{v}', ecosystem:'npm', name:'{n}', version:'{v}'}})"
BUILD = [
    "CREATE (:Service {name:'web', format:'npm', ecosystem:'npm', pv_count:4, direct_count:1}),"
    "(:Service {name:'api', format:'npm', ecosystem:'npm', pv_count:1, direct_count:1})",
    "CREATE (:Package {key:'npm:bad', ecosystem:'npm', name:'bad'}),"
    "(:Package {key:'npm:@sc/pkg', ecosystem:'npm', name:'@sc/pkg'})",
    "CREATE (:Advisory {id:'ADV-1', summary:'prototype pollution in bad', severity:'HIGH'}),"
    "(:Advisory {id:'ADV-2', summary:'scoped issue', severity:'LOW'})",
    *[PV.format(n=n, v=v) for n, v in (("a", 1), ("b", 1), ("bad", 1), ("@sc/pkg", 1))],
    "MATCH (v:PackageVersion {name:'bad'}), (p:Package {key:'npm:bad'}) "
    "CREATE (v)-[:RESOLVES_TO]->(p)",
    "MATCH (v:PackageVersion {name:'@sc/pkg'}), (p:Package {key:'npm:@sc/pkg'}) "
    "CREATE (v)-[:RESOLVES_TO]->(p)",
    "MATCH (s:Service {name:'web'}), (a:PackageVersion {name:'a'}) "
    "CREATE (s)-[:USES_VERSION {via:'web'}]->(a)",
    "MATCH (a:PackageVersion {name:'a'}), (b:PackageVersion {name:'b'}) "
    "CREATE (a)-[:DEPENDS_ON {via:'web'}]->(b)",
    # cycle b -> a
    "MATCH (a:PackageVersion {name:'a'}), (b:PackageVersion {name:'b'}) "
    "CREATE (b)-[:DEPENDS_ON {via:'web'}]->(a)",
    "MATCH (b:PackageVersion {name:'b'}), (v:PackageVersion {name:'bad'}) "
    "CREATE (b)-[:DEPENDS_ON {via:'web'}]->(v)",
    "MATCH (a:PackageVersion {name:'a'}), (v:PackageVersion {name:'bad'}) "
    "CREATE (a)-[:DEPENDS_ON {via:'web'}]->(v)",
    "MATCH (s:Service {name:'api'}), (v:PackageVersion {name:'@sc/pkg'}) "
    "CREATE (s)-[:USES_VERSION {via:'api'}]->(v)",
    "MATCH (a:Advisory {id:'ADV-1'}), (v:PackageVersion {name:'bad'}), (p:Package {key:'npm:bad'}) "
    "CREATE (a)-[:AFFECTS]->(v), (a)-[:AFFECTS {fixed:['2'], ranges:'[]', versions:['1']}]->(p)",
    "MATCH (a:Advisory {id:'ADV-2'}), (v:PackageVersion {name:'@sc/pkg'}), "
    "(p:Package {key:'npm:@sc/pkg'}) "
    "CREATE (a)-[:AFFECTS]->(v), (a)-[:AFFECTS {fixed:[], ranges:'[]', versions:['1']}]->(p)",
]


def scenario(tmp_path, coro):
    async def go() -> Any:
        repo = await Repository.open(str(tmp_path / "s.rl"))
        try:
            await repo.ensure_schema()

            def build(conn: Any) -> None:
                cur = conn.cursor()
                for stmt in BUILD:
                    cur.execute(stmt)

            await repo.run(build, write=True)
            return await coro(repo)
        finally:
            await repo.close()

    return asyncio.run(go())


def test_all_paths_acyclic_ordered_and_limited(tmp_path):
    async def q(repo):
        return (
            await repo.all_paths("web", "npm:bad@1", 8, 10),
            await repo.all_paths("web", "npm:bad@1", 8, 1),
            await repo.all_paths("web", "npm:bad@1", 1, 10),
        )

    full, limited, shallow = scenario(tmp_path, q)
    assert [r["len"] for r in full] == [2, 3]
    for r in full:
        names = [n["name"] for n in r["path"]]
        assert len(names) == len(set(names))
    assert len(limited) == 1 and limited[0]["len"] == 2
    assert shallow == []


def test_all_paths_rejects_depth_outside_1_to_13(tmp_path):
    async def q(repo):
        for bad in (0, 14):
            with pytest.raises(ValueError):
                await repo.all_paths("web", "npm:bad@1", bad, 5)

    scenario(tmp_path, q)


def test_service_exposures_all_and_one(tmp_path):
    async def q(repo):
        return await repo.service_exposures(None), await repo.service_exposures("api")

    everyone, one = scenario(tmp_path, q)
    assert [(r["service"], r["advisory"], r["len"]) for r in everyone] == [
        ("api", "ADV-2", 1),
        ("web", "ADV-1", 2),
    ]
    assert [r["service"] for r in one] == ["api"]
    assert everyone[0]["name"] == "@sc/pkg" and everyone[1]["fixed"] == ["2"]


def test_package_lookups_with_scoped_names(tmp_path):
    async def q(repo):
        return (
            await repo.package_exists("npm", "@sc/pkg"),
            await repo.package_exists("npm", "nope"),
            await repo.advisories_for_package("npm", "@sc/pkg"),
            await repo.advisories_for_package("npm", "bad"),
        )

    assert scenario(tmp_path, q) == (True, False, ["ADV-2"], ["ADV-1"])


def test_lists_and_gets(tmp_path):
    async def q(repo):
        return (
            await repo.list_services(),
            await repo.get_service("web"),
            await repo.get_service("zzz"),
            await repo.list_advisories(1, 0),
            await repo.list_advisories(10, 1),
            await repo.get_advisory("ADV-1"),
            await repo.get_advisory("nope"),
        )

    services, web, none, first, rest, adv, no_adv = scenario(tmp_path, q)
    assert [s["name"] for s in services] == ["api", "web"]
    assert web["pv_count"] == 4 and none is None
    assert [a["id"] for a in first] == ["ADV-1"] and [a["id"] for a in rest] == ["ADV-2"]
    assert adv["severity"] == "HIGH" and no_adv is None


def test_search_merges_advisories_and_packages(tmp_path):
    async def q(repo):
        return await repo.search("bad", 10), await repo.search("bad", 1)

    hits, one = scenario(tmp_path, q)
    kinds = {h["kind"] for h in hits}
    assert kinds == {"advisory", "package"}
    assert [h["score"] for h in hits] == sorted((h["score"] for h in hits), reverse=True)
    assert len(one) == 1
