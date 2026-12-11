"""GET /services and /services/{name}/exposures on a hand-built store (Requirement 8)."""
import functools
from pathlib import Path

from fastapi.testclient import TestClient

from blast_radius.app import create_app
from blast_radius.config import Settings

PV = "CREATE (:PackageVersion {{key:'npm:{n}@1', ecosystem:'npm', name:'{n}', version:'1'}})"
PKG = "CREATE (:Package {{key:'npm:{n}', ecosystem:'npm', name:'{n}'}})"
AFF = (
    "MATCH (a:Advisory {{id:'{adv}'}}), (v:PackageVersion {{name:'{n}'}}), "
    "(p:Package {{key:'npm:{n}'}}) "
    "CREATE (a)-[:AFFECTS]->(v), "
    "(a)-[:AFFECTS {{fixed:['{fx}'], ranges:'[]', versions:['1']}}]->(p)"
)
RES = (
    "MATCH (v:PackageVersion {{name:'{n}'}}), (p:Package {{key:'npm:{n}'}}) "
    "CREATE (v)-[:RESOLVES_TO]->(p)"
)
EDGE = (
    "MATCH (x:PackageVersion {{key:'{a}'}}), (y:PackageVersion {{key:'{b}'}}) "
    "CREATE (x)-[:{t} {{via:'{via}'}}]->(y)"
)


def _build() -> list[str]:
    stmts = [
        "CREATE (:Service {name:'web', format:'npm-lock', ecosystem:'npm', source_file:'a.json',"
        " sha256:'s1', imported_at:'2024-01-01T00:00:00Z', pv_count:4, direct_count:2}),"
        "(:Service {name:'clean', format:'npm-lock', ecosystem:'npm', source_file:'b.json',"
        " sha256:'s2', imported_at:'2024-01-01T00:00:00Z', pv_count:1, direct_count:1})",
        "CREATE (:Advisory {id:'ADV-B', summary:'low one', severity:'LOW'}),"
        "(:Advisory {id:'ADV-A', summary:'crit two', severity:'CRITICAL'}),"
        "(:Advisory {id:'ADV-C', summary:'crit three', severity:'CRITICAL'}),"
        "(:Advisory {id:'ADV-D', summary:'low direct', severity:'LOW'})",
    ]
    for n in ("mid", "x", "y", "z", "w", "clean1"):
        stmts += [PV.format(n=n), PKG.format(n=n), RES.format(n=n)]
    stmts += [
        "MATCH (s:Service {name:'web'}), (v:PackageVersion {name:'mid'}) "
        "CREATE (s)-[:USES_VERSION {via:'web'}]->(v)",
    ]
    stmts += [
        "MATCH (s:Service {name:'web'}), (v:PackageVersion {name:'z'}) "
        "CREATE (s)-[:USES_VERSION {via:'web'}]->(v)",
        "MATCH (s:Service {name:'clean'}), (v:PackageVersion {name:'clean1'}) "
        "CREATE (s)-[:USES_VERSION {via:'clean'}]->(v)",
        EDGE.format(a="npm:mid@1", b="npm:x@1", t="DEPENDS_ON", via="web"),
        EDGE.format(a="npm:mid@1", b="npm:y@1", t="DEPENDS_ON", via="web"),
        # ADV-A and ADV-C: transitive length 2 (equal); ADV-B: transitive length 2 (LOW);
        # ADV-D: direct (length 1, LOW)
        AFF.format(adv="ADV-A", n="x", fx="2"),
        AFF.format(adv="ADV-C", n="y", fx="3"),
        AFF.format(adv="ADV-B", n="x", fx="2"),
        AFF.format(adv="ADV-D", n="z", fx="9"),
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


def test_service_exposures_ordered_and_scoped(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        _seed(client)
        body = client.get("/api/services/web/exposures").json()
        assert body["service"] == "web"
        shape = [
            (e["severity"], e["scope"], e["shortest_path"]["length"]) for e in body["entries"]
        ]
        assert shape == [
            ("CRITICAL", "transitive", 2),
            ("CRITICAL", "transitive", 2),
            ("LOW", "direct", 1),
            ("LOW", "transitive", 2),
        ]
        order = [e["advisory_id"] for e in body["entries"]]
        assert order == ["ADV-A", "ADV-C", "ADV-D", "ADV-B"]
        first = body["entries"][0]
        assert first["fixed_versions"] == ["2"]
        assert [n["name"] for n in first["shortest_path"]["nodes"]] == ["web", "mid", "x"]
        assert first["affected"] == {"ecosystem": "npm", "name": "x", "version": "1"}


def test_unknown_service_404_and_empty_200(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        _seed(client)
        missing = client.get("/api/services/nope/exposures")
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "service_not_found"
        empty = client.get("/api/services/clean/exposures")
        assert empty.status_code == 200
        assert empty.json() == {"service": "clean", "entries": []}
        assert client.get("/api/services/bad%20name/exposures").status_code == 422


def test_list_services_provenance_and_counts(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        _seed(client)
        rows = client.get("/api/services").json()
        assert [r["name"] for r in rows] == ["clean", "web"]
        web = rows[1]
        assert web["exposure_count"] == 4
        assert web["sha256"] == "s1"
        assert web["package_version_count"] == 4
        assert rows[0]["exposure_count"] == 0
