"""Q-R1 on a hand-built graph in a real Relate store (Requirements 7.1, 7.4)."""

import asyncio
from typing import Any

from blast_radius.db.repo import Repository

BUILD = [
    "CREATE (:Service {name:'web'}), (:Service {name:'api'}), (:Service {name:'other'})",
    "CREATE (:Advisory {id:'ADV-1'})",
    *[
        f"CREATE (:PackageVersion {{key:'npm:{n}@1', ecosystem:'npm', name:'{n}', version:'1'}})"
        for n in ("a", "b", "bad")
    ],
    "MATCH (s:Service {name:'web'}), (a:PackageVersion {name:'a'}) "
    "CREATE (s)-[:USES_VERSION {via:'web'}]->(a)",
    "MATCH (a:PackageVersion {name:'a'}), (b:PackageVersion {name:'b'}) "
    "CREATE (a)-[:DEPENDS_ON {via:'web'}]->(b)",
    "MATCH (b:PackageVersion {name:'b'}), (v:PackageVersion {name:'bad'}) "
    "CREATE (b)-[:DEPENDS_ON {via:'web'}]->(v)",
    # api reaches the bad version directly
    "MATCH (s:Service {name:'api'}), (v:PackageVersion {name:'bad'}) "
    "CREATE (s)-[:USES_VERSION {via:'api'}]->(v)",
    # other has an edge chain owned by another service: must not count
    "MATCH (s:Service {name:'other'}), (a:PackageVersion {name:'a'}) "
    "CREATE (s)-[:USES_VERSION {via:'other'}]->(a)",
    "MATCH (v:PackageVersion {name:'bad'}), (adv:Advisory) CREATE (adv)-[:AFFECTS]->(v)",
]


def run_scenario(tmp_path, coro):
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


def test_exposure_returns_services_lengths_and_paths(tmp_path):
    rows = run_scenario(tmp_path, lambda repo: repo.exposure_for_advisory("ADV-1"))
    assert [(r["service"], r["len"]) for r in rows] == [("api", 1), ("web", 3)]
    assert rows[1]["vkey"] == "npm:bad@1"
    assert [(n["label"], n["name"]) for n in rows[1]["path"]] == [
        ("Service", "web"),
        ("PackageVersion", "a"),
        ("PackageVersion", "b"),
        ("PackageVersion", "bad"),
    ]
    assert rows[0]["path"][-1]["version"] == "1"


def test_maxlen_excludes_longer_paths_and_unknown_advisory_is_empty(tmp_path):
    async def go(repo):
        return (
            await repo.exposure_for_advisory("ADV-1", maxlen=2),
            await repo.exposure_for_advisory("NOPE"),
        )

    short, missing = run_scenario(tmp_path, go)
    assert [r["service"] for r in short] == ["api"]
    assert missing == []


def test_attach_gate_advisory_creates_affects_edges(tmp_path):
    async def go(repo):
        await repo.attach_gate_advisory("GATE-1", "gate", ["npm:b@1"])
        await repo.attach_gate_advisory("GATE-1", "gate", ["npm:b@1"])  # idempotent
        return await repo.exposure_for_advisory("GATE-1")

    rows = run_scenario(tmp_path, go)
    assert [(r["service"], r["vkey"], r["len"]) for r in rows] == [("web", "npm:b@1", 2)]
