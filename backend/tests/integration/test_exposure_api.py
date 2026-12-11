"""Advisory and package exposure routes on a hand-built graph in a real Relate store."""
from typing import Any

import pytest
from fastapi.testclient import TestClient

from blast_radius.app import create_app
from blast_radius.config import Settings
from blast_radius.services.exposure import merge_paths, pick_one_per_service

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


@pytest.fixture
def client(tmp_path):
    app = create_app(Settings(store_path=str(tmp_path / "api.rl")))
    with TestClient(app) as c:
        def build(conn: Any) -> None:
            cur = conn.cursor()
            for stmt in BUILD:
                cur.execute(stmt)
        c.portal.call(lambda: app.state.repo.run(build, write=True))
        yield c


def test_shortest_exposure_with_direct_and_transitive(client):
    body = client.get("/api/advisories/ADV-1/exposure").json()
    assert body["advisory"]["severity"] == "HIGH"
    (svc,) = body["exposed_services"]
    assert svc["service"] == "web" and svc["scope"] == "transitive"
    assert svc["shortest_path"]["length"] == 2 and svc["extra_paths"] == []
    assert [n["name"] for n in svc["shortest_path"]["nodes"]] == ["web", "a", "bad"]
    assert body["fixed_versions"] == {"npm:bad": ["2"]}
    scoped = client.get("/api/advisories/ADV-2/exposure").json()["exposed_services"]
    assert scoped[0]["scope"] == "direct" and scoped[0]["shortest_path"]["length"] == 1


def test_paths_all_adds_acyclic_extra_path_and_bounds(client):
    body = client.get("/api/advisories/ADV-1/exposure?paths=all").json()
    (svc,) = body["exposed_services"]
    assert [n["name"] for n in svc["extra_paths"][0]["nodes"]] == ["web", "a", "b", "bad"]
    assert len(svc["extra_paths"]) == 1 and svc["paths_truncated"] is False
    one = client.get("/api/advisories/ADV-1/exposure?paths=all&max_paths_per_service=1")
    assert len(one.json()["exposed_services"][0]["extra_paths"]) == 1
    shallow = client.get("/api/advisories/ADV-1/exposure?paths=all&max_depth=1").json()
    (only,) = shallow["exposed_services"]
    assert only["shortest_path"]["length"] == 2 and only["extra_paths"] == []


def test_package_exposure_scoped_name_and_404(client):
    body = client.get("/api/packages/npm/@sc/pkg/exposure").json()
    assert body["package"] == {"ecosystem": "npm", "name": "@sc/pkg"}
    assert [a["advisory"]["id"] for a in body["advisories"]] == ["ADV-2"]
    assert body["advisories"][0]["exposed_services"][0]["service"] == "api"
    missing = client.get("/api/packages/npm/nope/exposure")
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "package_not_found"


def test_advisory_routes_404_422_and_list(client):
    r = client.get("/api/advisories/NOPE/exposure")
    assert r.status_code == 404 and r.json()["error"]["code"] == "advisory_not_found"
    assert client.get("/api/advisories/NOPE").status_code == 404
    for q in ("max_depth=13", "max_depth=0", "max_paths_per_service=21", "paths=bogus"):
        bad = client.get(f"/api/advisories/ADV-1/exposure?{q}")
        assert bad.status_code == 422 and bad.json()["error"]["code"] == "validation_error"
    assert client.get("/api/advisories/ADV-1/exposure?max_depth=12").status_code == 200
    assert [a["id"] for a in client.get("/api/advisories").json()] == ["ADV-1", "ADV-2"]
    assert client.get("/api/advisories/ADV-1").json()["id"] == "ADV-1"
    only = client.get("/api/advisories?exposed_only=true&limit=1&offset=1").json()
    assert [a["id"] for a in only] == ["ADV-2"]


def _row(svc: str, ln: int, *names: str) -> dict[str, Any]:
    return {"service": svc, "len": ln, "path": [{"name": n, "version": "1"} for n in names]}


def test_pick_one_per_service_min_length_then_path_text():
    rows = [
        _row("s", 2, "s", "z", "x"),
        _row("s", 2, "s", "a", "x"),
        _row("s", 3, "s", "0", "1", "x"),
        _row("t", 1, "t", "x"),
    ]
    picked = pick_one_per_service(rows)
    assert [(r["service"], r["path"][1]["name"]) for r in picked] == [("s", "a"), ("t", "x")]


def test_merge_paths_dedupes_shortest_and_caps():
    short = _row("s", 2, "s", "a", "x")
    cands = [short, _row("s", 3, "s", "b", "c", "x"), _row("s", 3, "s", "b", "c", "x"),
             _row("s", 4, "s", "d", "e", "f", "x")]
    extras, trunc = merge_paths(short, cands, 5)
    assert len(extras) == 2 and not trunc
    extras, trunc = merge_paths(short, cands, 1)
    assert len(extras) == 1 and trunc
