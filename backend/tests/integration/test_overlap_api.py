# ruff: noqa: E501
"""Shared exposure, service comparison and the TOML lockfile imports through the API (Req 2, 3, 10, 12).

Real Relate store. The advisory below is a synthetic test record, not a real OSV entry.
"""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from blast_radius.app import create_app
from blast_radius.config import Settings
from blast_radius.services.overlap import compare, reachable_versions, shared_exposure

FIXTURES = Path(__file__).parents[1] / "fixtures"
OCTET = {"content-type": "application/octet-stream"}
ADVISORY = {
    "id": "TEST-URLLIB3-0001",
    "modified": "2026-01-01T00:00:00Z",
    "summary": "Synthetic advisory for urllib3 (test fixture)",
    "database_specific": {"severity": "HIGH"},
    "affected": [
        {
            "package": {"ecosystem": "PyPI", "name": "urllib3"},
            "ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "0"}, {"fixed": "1.26.5"}]}],
        }
    ],
}


@pytest.fixture()
def client(tmp_path: Path):
    from blast_radius.__main__ import main

    osv = tmp_path / "osv"
    osv.mkdir()
    (osv / "TEST-URLLIB3-0001.json").write_text(json.dumps(ADVISORY))
    store = tmp_path / "s.rl"
    assert main(["reset", "--store", str(store)]) == 0
    assert main(["import-advisories", "--store", str(store), "--dir", str(osv)]) == 0
    settings = Settings(store_path=str(store), static_dir=str(tmp_path / "no-ui"))
    with TestClient(create_app(settings)) as c:
        for name, fmt, fixture in (
            ("uv-app", "uv", "uv.lock"),
            ("poetry-app", "poetry", "poetry.lock"),
            ("rust-app", "cargo", "Cargo.lock"),
        ):
            r = c.post(
                f"/api/services/{name}/lockfile?format={fmt}&filename={fixture}",
                content=(FIXTURES / fixture).read_bytes(),
                headers=OCTET,
            )
            assert r.status_code == 200, r.text
        yield c


def test_toml_lockfiles_become_services(client: TestClient) -> None:
    services = {s["name"]: s for s in client.get("/api/services").json()}
    assert services["uv-app"]["format"] == "uv-lock"
    assert services["poetry-app"]["format"] == "poetry-lock"
    assert services["rust-app"]["ecosystem"] == "crates.io"
    assert services["rust-app"]["package_version_count"] == 6
    exp = client.get("/api/services/uv-app/exposures").json()["entries"]
    assert [(e["advisory_id"], e["affected"]["name"], e["shortest_path"]["length"]) for e in exp] == [
        ("TEST-URLLIB3-0001", "urllib3", 2)
    ]


def test_shared_exposure_orders_and_filters(client: TestClient) -> None:
    body = client.get("/api/shared-exposure?min_services=2").json()
    assert [e["advisory_id"] for e in body["entries"]] == ["TEST-URLLIB3-0001"]
    entry = body["entries"][0]
    assert entry["service_count"] == 2
    assert [(s["service"], s["package"]["version"]) for s in entry["services"]] == [
        ("poetry-app", "1.26.4"),
        ("uv-app", "1.26.4"),
    ]
    assert client.get("/api/shared-exposure?min_services=3").json()["entries"] == []
    assert client.get("/api/shared-exposure?min_services=0").status_code == 422


def test_compare_two_services(client: TestClient) -> None:
    body = client.get("/api/compare?a=uv-app&b=poetry-app").json()
    shared = sorted(p["name"] for p in body["shared"])
    assert shared == ["certifi", "click", "jinja2", "markupsafe", "requests", "urllib3"]
    assert sorted(p["name"] for p in body["only_a"]) == ["idna", "pytest"]
    assert sorted(p["name"] for p in body["only_b"]) == ["flask", "itsdangerous", "werkzeug"]
    assert body["jaccard"] == round(6 / 11, 3)
    assert client.get("/api/compare?a=uv-app&b=uv-app").status_code == 422
    assert client.get("/api/compare?a=uv-app&b=missing").status_code == 404


def test_invalid_toml_upload_reports_line(client: TestClient) -> None:
    r = client.post("/api/services/bad/lockfile?format=uv", content=b"[[package]\n", headers=OCTET)
    assert r.status_code == 422
    assert r.json()["error"]["details"][0]["location"] == "line 1"


def test_reachable_versions_handles_cycles() -> None:
    edges = [
        {"src_label": "Service", "src": None, "dst": "a", "eco": "npm", "name": "a", "version": "1"},
        {"src_label": "PackageVersion", "src": "a", "dst": "b", "eco": "npm", "name": "b", "version": "1"},
        {"src_label": "PackageVersion", "src": "b", "dst": "a", "eco": "npm", "name": "a", "version": "1"},
        {"src_label": "PackageVersion", "src": "x", "dst": "y", "eco": "npm", "name": "y", "version": "1"},
    ]
    assert list(reachable_versions(edges)) == ["a", "b"]  # y is not reachable from the service
    assert compare({}, {})["jaccard"] == 0.0


def test_shared_exposure_tie_break_and_one_row_per_service() -> None:
    def row(svc: str, adv: str, ver: str, length: int) -> dict:
        return {"service": svc, "advisory": adv, "vkey": f"npm:p@{ver}", "eco": "npm", "name": "p",
                "version": ver, "len": length, "severity": "LOW", "summary": ""}  # fmt: skip

    rows = [row("s1", "B", "1", 3), row("s1", "B", "2", 1), row("s2", "B", "1", 2), row("s1", "A", "1", 1),
            row("s2", "A", "1", 1)]  # fmt: skip
    out = shared_exposure(rows, 2)
    assert [e["advisory_id"] for e in out] == ["A", "B"]  # equal counts: id ascending
    s1 = next(s for s in out[1]["services"] if s["service"] == "s1")
    assert (s1["path_length"], s1["package"]["version"]) == (1, "2")


def test_exposure_cache_is_cleared_by_an_import(client: TestClient) -> None:
    before = {s["name"]: s["exposure_count"] for s in client.get("/api/services").json()}
    assert "late-app" not in before
    r = client.post(
        "/api/services/late-app/lockfile?format=pip",
        content=b"urllib3==1.26.4\n",
        headers=OCTET,
    )
    assert r.status_code == 200
    after = {s["name"]: s["exposure_count"] for s in client.get("/api/services").json()}
    assert after["late-app"] == 1
    shared = client.get("/api/shared-exposure?min_services=3").json()["entries"]
    assert [e["advisory_id"] for e in shared] == ["TEST-URLLIB3-0001"]
