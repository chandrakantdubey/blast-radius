"""The built UI is served from FastAPI with an index.html fallback (Requirement 15.1)."""
from pathlib import Path

from fastapi.testclient import TestClient

from blast_radius.app import create_app
from blast_radius.config import Settings


def _app(tmp_path: Path, dist: Path) -> TestClient:
    settings = Settings(store_path=str(tmp_path / "s.rl"), static_dir=str(dist))
    return TestClient(create_app(settings))


def test_index_and_spa_fallback_served_when_dist_exists(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text('<div id="root"></div>')
    (dist / "assets" / "app.js").write_text("console.log(1)")
    with _app(tmp_path, dist) as client:
        assert '<div id="root"' in client.get("/").text
        assert '<div id="root"' in client.get("/some/deep/link").text
        assert client.head("/").status_code == 200
        assert client.get("/assets/app.js").text == "console.log(1)"
        assert client.get("/api/health").json()["status"] == "ok"
        missing = client.get("/api/does-not-exist")
        assert missing.status_code == 404


def test_no_ui_mount_without_dist(tmp_path: Path) -> None:
    with _app(tmp_path, tmp_path / "missing") as client:
        assert client.get("/").status_code == 404
