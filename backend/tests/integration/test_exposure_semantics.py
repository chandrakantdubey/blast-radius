"""Exposure semantics and the query_timeout mapping on a real Relate store (no mocks).

Graph: ``web`` reaches bad@1 (affected) through a@1 and through a cycle a@1 <-> b@1.
``api`` resolves the same package ``bad`` at 2 (not affected) and also uses a@2, which
depends on bad@2. A second advisory ADV-3 affects the same package.
"""
import socket
import threading
import time
from typing import Any

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from blast_radius.app import create_app
from blast_radius.config import Settings
from blast_radius.db import worker as worker_module

PV = "CREATE (:PackageVersion {{key:'npm:{n}@{v}', ecosystem:'npm', name:'{n}', version:'{v}'}})"


def _edge(kind: str, a: str, b: str, props: str) -> str:
    return (
        f"MATCH (x:PackageVersion {{key:'{a}'}}), (y:PackageVersion {{key:'{b}'}}) "
        f"CREATE (x)-[:{kind} {props}]->(y)"
    )


BUILD = [
    "CREATE (:Service {name:'web', format:'npm', ecosystem:'npm', pv_count:3, direct_count:1}),"
    "(:Service {name:'api', format:'npm', ecosystem:'npm', pv_count:3, direct_count:2})",
    "CREATE (:Package {key:'npm:bad', ecosystem:'npm', name:'bad'})",
    "CREATE (:Advisory {id:'ADV-1', summary:'one', severity:'HIGH'}),"
    "(:Advisory {id:'ADV-3', summary:'three', severity:'LOW'})",
    *[PV.format(n=n, v=v) for n, v in (("a", 1), ("a", 2), ("b", 1), ("bad", 1), ("bad", 2))],
    "MATCH (v:PackageVersion {name:'bad'}), (p:Package {key:'npm:bad'}) "
    "CREATE (v)-[:RESOLVES_TO]->(p)",
    "MATCH (s:Service {name:'web'}), (a:PackageVersion {key:'npm:a@1'}) "
    "CREATE (s)-[:USES_VERSION {via:'web'}]->(a)",
    _edge("DEPENDS_ON", "npm:a@1", "npm:b@1", "{via:'web'}"),
    _edge("DEPENDS_ON", "npm:b@1", "npm:a@1", "{via:'web'}"),
    _edge("DEPENDS_ON", "npm:b@1", "npm:bad@1", "{via:'web'}"),
    "MATCH (s:Service {name:'api'}), (a:PackageVersion {key:'npm:a@2'}) "
    "CREATE (s)-[:USES_VERSION {via:'api'}]->(a)",
    "MATCH (s:Service {name:'api'}), (a:PackageVersion {key:'npm:bad@2'}) "
    "CREATE (s)-[:USES_VERSION {via:'api'}]->(a)",
    _edge("DEPENDS_ON", "npm:a@2", "npm:bad@2", "{via:'api'}"),
    "MATCH (a:Advisory {id:'ADV-1'}), (v:PackageVersion {key:'npm:bad@1'}), "
    "(p:Package {key:'npm:bad'}) "
    "CREATE (a)-[:AFFECTS]->(v), (a)-[:AFFECTS {fixed:['2'], ranges:'[]', versions:['1']}]->(p)",
    "MATCH (a:Advisory {id:'ADV-3'}), (v:PackageVersion {key:'npm:bad@1'}), "
    "(p:Package {key:'npm:bad'}) "
    "CREATE (a)-[:AFFECTS]->(v), (a)-[:AFFECTS {fixed:['3'], ranges:'[]', versions:['1']}]->(p)",
]


def _build(app: Any, client: TestClient) -> None:
    def job(conn: Any) -> None:
        cur = conn.cursor()
        for stmt in BUILD:
            cur.execute(stmt)

    client.portal.call(lambda: app.state.repo.run(job, write=True))


@pytest.fixture
def client(tmp_path):
    app = create_app(Settings(store_path=str(tmp_path / "sem.rl")))
    with TestClient(app) as c:
        _build(app, c)
        yield c


def test_cycle_terminates_and_paths_are_acyclic(client):
    body = client.get("/api/advisories/ADV-1/exposure?paths=all&max_depth=12").json()
    (svc,) = body["exposed_services"]
    assert [n["name"] for n in svc["shortest_path"]["nodes"]] == ["web", "a", "b", "bad"]
    assert svc["extra_paths"] == []
    assert svc["paths_truncated"] is False


def test_other_resolution_of_same_package_is_not_exposed(client):
    """api uses bad@2 (and reaches it via a@2); no path to the affected bad@1 exists."""
    exposed = client.get("/api/advisories/ADV-1/exposure?paths=all").json()["exposed_services"]
    assert [s["service"] for s in exposed] == ["web"]
    assert client.get("/api/services/api/exposures").json() == {"service": "api", "entries": []}
    web = client.get("/api/services/web/exposures").json()
    assert [e["advisory_id"] for e in web["entries"]] == ["ADV-1", "ADV-3"]


def test_package_exposure_covers_all_advisories(client):
    body = client.get("/api/packages/npm/bad/exposure").json()
    assert [a["advisory"]["id"] for a in body["advisories"]] == ["ADV-1", "ADV-3"]
    for entry in body["advisories"]:
        assert [s["service"] for s in entry["exposed_services"]] == ["web"]
    assert body["advisories"][0]["fixed_versions"] == {"npm:bad": ["2"]}
    assert body["advisories"][1]["fixed_versions"] == {"npm:bad": ["3"]}


def test_query_timeout_maps_to_503_in_process(tmp_path, monkeypatch):
    app = create_app(Settings(store_path=str(tmp_path / "t.rl")))
    with TestClient(app) as c:
        _build(app, c)
        monkeypatch.setattr(worker_module, "READ_TIMEOUT_S", 1e-9)
        r = c.get("/api/advisories/ADV-1/exposure?paths=all")
        assert r.status_code == 503 and r.json()["error"]["code"] == "query_timeout"
        monkeypatch.undo()
        assert c.get("/api/advisories/ADV-1/exposure").status_code == 200


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_query_timeout_maps_to_503_on_live_server(tmp_path, monkeypatch):
    app = create_app(Settings(store_path=str(tmp_path / "live.rl")))
    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                if httpx.get(f"{base}/api/health", timeout=2).status_code < 500:
                    break
            except httpx.TransportError:
                time.sleep(0.1)
        else:
            pytest.fail("server did not start")

        def job(conn: Any) -> None:
            cur = conn.cursor()
            for stmt in BUILD:
                cur.execute(stmt)

        app.state.repo.worker.submit(job, write=True).result(30)
        ok = httpx.get(f"{base}/api/advisories/ADV-1/exposure", timeout=10)
        assert ok.status_code == 200
        monkeypatch.setattr(worker_module, "READ_TIMEOUT_S", 1e-9)
        slow = httpx.get(f"{base}/api/advisories/ADV-1/exposure?paths=all", timeout=10)
        assert slow.status_code == 503
        assert slow.json()["error"]["code"] == "query_timeout"
        monkeypatch.undo()
        assert httpx.get(f"{base}/api/advisories/ADV-1/exposure", timeout=10).status_code == 200
    finally:
        server.should_exit = True
        thread.join(15)
