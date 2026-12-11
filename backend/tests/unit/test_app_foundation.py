"""App factory, error envelope, and health/stats routes (real Relate store, no mocks)."""
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient

from blast_radius.app import create_app, discover_routers
from blast_radius.config import Settings
from blast_radius.errors import ApiError, QueryTimeout

BACKEND = Path(__file__).resolve().parents[2]


def _app(tmp_path: Path, **kw):
    store = tmp_path / "t.rl"
    return create_app(Settings(store_path=str(store), static_dir=str(store) + ".no-ui", **kw))


def test_health_and_stats(tmp_path: Path) -> None:
    with TestClient(_app(tmp_path)) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        body = health.json()
        assert body["status"] == "ok"
        assert body["store"] == "t.rl"
        assert body["read_only"] is False
        stats = client.get("/api/stats")
        assert stats.status_code == 200
        assert stats.json()["total_nodes"] == 0
        assert stats.json()["total_relationships"] == 0


def test_router_discovery_finds_health() -> None:
    assert len(discover_routers()) >= 1


def test_error_envelopes(tmp_path: Path) -> None:
    app = _app(tmp_path)
    router = APIRouter()

    @router.get("/boom/api")
    async def api_err():
        raise ApiError("advisory_not_found", 404, "Advisory X was not found")

    @router.get("/boom/timeout")
    async def timeout():
        raise QueryTimeout("timed out")

    @router.get("/boom/other")
    async def other():
        raise RuntimeError("secret /etc/passwd")

    @router.get("/boom/val")
    async def val(n: int):
        return {"n": n}

    app.include_router(router)
    with TestClient(app, raise_server_exceptions=False) as client:
        r = client.get("/boom/api")
        assert r.status_code == 404
        assert r.json() == {
            "error": {
                "code": "advisory_not_found",
                "message": "Advisory X was not found",
                "details": [],
            }
        }
        assert client.get("/boom/timeout").status_code == 503
        assert client.get("/boom/timeout").json()["error"]["code"] == "query_timeout"
        r = client.get("/boom/other")
        assert r.status_code == 500
        assert r.json()["error"]["code"] == "internal_error"
        assert "passwd" not in r.text
        r = client.get("/boom/val?n=x")
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "validation_error"
        assert r.json()["error"]["details"][0]["field"] == "query.n"
        assert client.get("/api/nope").json()["error"]["code"] == "not_found"


def test_serve_missing_store_exits_2(tmp_path: Path) -> None:
    missing = tmp_path / "missing.rl"
    proc = subprocess.run(
        [sys.executable, "-m", "blast_radius", "serve", "--store", str(missing)],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        timeout=60,
        env={"PYTHONPATH": str(BACKEND / "src"), "PATH": "/usr/bin:/bin"},
    )
    assert proc.returncode == 2
    assert str(missing) in proc.stderr
    assert "reseed" in proc.stderr


@pytest.mark.parametrize("host_default", ["127.0.0.1"])
def test_serve_defaults_to_loopback(host_default: str) -> None:
    from blast_radius.__main__ import build_parser

    args = build_parser().parse_args(["serve"])
    assert args.host == host_default
    assert args.read_only is False


def test_serve_locked_store_exits_3(tmp_path: Path) -> None:
    store = tmp_path / "locked.rl"
    env = {"PYTHONPATH": str(BACKEND / "src"), "PATH": "/usr/bin:/bin"}
    holder = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import relate,sys,time;c=relate.connect(sys.argv[1]);print('ok',flush=True);"
            "time.sleep(60)",
            str(store),
        ],
        stdout=subprocess.PIPE,
        text=True,
        env=env,
    )
    try:
        assert holder.stdout is not None
        assert holder.stdout.readline().strip() == "ok"
        proc = subprocess.run(
            [sys.executable, "-m", "blast_radius", "serve", "--store", str(store)],
            cwd=BACKEND,
            capture_output=True,
            text=True,
            timeout=60,
            env=env,
        )
        assert proc.returncode == 3
        assert "locked" in proc.stderr
    finally:
        holder.kill()
        holder.wait()
