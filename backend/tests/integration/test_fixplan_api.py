"""GET /fix-plan on a hand-built store with real Relate (Requirements 9.1, 9.7, 9.8)."""
import functools
from pathlib import Path

from fastapi.testclient import TestClient

from blast_radius.app import create_app
from blast_radius.config import Settings

PV = (
    "CREATE (:PackageVersion "
    "{{key:'npm:{n}@1.0.0', ecosystem:'npm', name:'{n}', version:'1.0.0'}})"
)
PKG = "CREATE (:Package {{key:'npm:{n}', ecosystem:'npm', name:'{n}'}})"
RES = (
    "MATCH (v:PackageVersion {{name:'{n}'}}), (p:Package {{key:'npm:{n}'}}) "
    "CREATE (v)-[:RESOLVES_TO]->(p)"
)
AFF = (
    "MATCH (a:Advisory {{id:'{adv}'}}), (v:PackageVersion {{name:'{n}'}}), "
    "(p:Package {{key:'npm:{n}'}}) "
    "CREATE (a)-[:AFFECTS]->(v), "
    "(a)-[:AFFECTS {{fixed:{fx}, ranges:'[]', versions:['1.0.0']}}]->(p)"
)
USES = (
    "MATCH (s:Service {{name:'{s}'}}), (v:PackageVersion {{name:'{n}'}}) "
    "CREATE (s)-[:USES_VERSION {{via:'{s}'}}]->(v)"
)
EDGE = (
    "MATCH (x:PackageVersion {{name:'{a}'}}), (y:PackageVersion {{name:'{b}'}}) "
    "CREATE (x)-[:DEPENDS_ON {{via:'{via}'}}]->(y)"
)


def _svc(name: str) -> str:
    return (
        f"CREATE (:Service {{name:'{name}', format:'npm-lock', ecosystem:'npm', "
        f"source_file:'{name}.json', sha256:'s', imported_at:'2024-01-01T00:00:00Z', "
        "pv_count:3, direct_count:1})"
    )


def _build() -> list[str]:
    stmts = [_svc("a"), _svc("b"), _svc("c")]
    stmts += [
        "CREATE (:Advisory {id:'ADV-1', summary:'one', severity:'HIGH'}),"
        "(:Advisory {id:'ADV-2', summary:'two', severity:'LOW'})"
    ]
    for n in ("ma", "mb", "shared", "stuck"):
        stmts += [PV.format(n=n), PKG.format(n=n), RES.format(n=n)]
    stmts += [
        USES.format(s="a", n="ma"),
        USES.format(s="b", n="mb"),
        USES.format(s="c", n="stuck"),
        EDGE.format(a="ma", b="shared", via="a"),
        EDGE.format(a="mb", b="shared", via="b"),
        AFF.format(adv="ADV-1", n="shared", fx="['2.0.0']"),
        AFF.format(adv="ADV-2", n="stuck", fx="[]"),
    ]
    return stmts


def _client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(Settings(store_path=str(tmp_path / "s.rl"))))


def _seed(client: TestClient) -> None:
    repo = client.app.state.repo

    def job(conn):
        cur = conn.cursor()
        for stmt in _build():
            cur.execute(stmt)

    client.portal.call(functools.partial(repo.run, job, write=True))


def test_plan_is_byte_stable_and_clears_shared_package(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        _seed(client)
        first = client.get("/api/fix-plan")
        second = client.get("/api/fix-plan")
        assert first.status_code == 200
        assert first.content == second.content
        body = first.json()
        assert body["scope"] == "all"
        assert "not provably minimal" in body["disclaimer"]
        assert body["total_pairs"] == 3
        assert len(body["steps"]) == 1
        step = body["steps"][0]
        got = (step["package"], step["from_version"], step["to_version"])
        assert got == ("shared", "1.0.0", "2.0.0")
        assert [s["service"] for s in step["services"]] == ["a", "b"]
        assert step["cleared_pairs"] == 2
        assert body["remaining_pairs"] == 1
        assert [(u["service"], u["reason"]) for u in body["unfixable"]] == [
            ("c", "no_fixed_version")
        ]


def test_single_service_and_errors(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        _seed(client)
        one = client.get("/api/fix-plan", params={"service": "a"}).json()
        assert one["scope"] == "a"
        assert one["total_pairs"] == 1
        assert one["steps"][0]["services"][0]["service"] == "a"
        missing = client.get("/api/fix-plan", params={"service": "nope"})
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "service_not_found"
        assert client.get("/api/fix-plan", params={"max_depth": 0}).status_code == 422
        assert client.get("/api/fix-plan", params={"max_depth": 13}).status_code == 422
        assert client.get("/api/fix-plan", params={"service": "bad name"}).status_code == 422
