"""Upload limits, traversal, read-only, CORS, logging and error hygiene (Req 1.8, 17, 18)."""

import ast
import json
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

from blast_radius.api.routes_upload import MAX_UPLOAD_BYTES, check_display_filename
from blast_radius.app import create_app
from blast_radius.config import Settings
from blast_radius.errors import ApiError
from blast_radius.logging_setup import JsonFormatter, request_id, sanitize

FIXTURES = Path(__file__).parents[1] / "fixtures"
SRC = Path(__file__).parents[2] / "src" / "blast_radius"
OCTET = {"content-type": "application/octet-stream"}


def _client(tmp_path: Path, **kw: object) -> TestClient:
    store = tmp_path / "s.rl"
    if kw.get("read_only"):
        with TestClient(create_app(Settings(store_path=str(store), static_dir=str(tmp_path)))):
            pass  # create the store so it can be opened read-only
    settings = Settings(store_path=str(store), static_dir=str(tmp_path / "no-ui"), **kw)  # type: ignore[arg-type]
    return TestClient(create_app(settings))


def test_upload_imports_and_is_idempotent(tmp_path: Path) -> None:
    body = (FIXTURES / "package-lock.v3.json").read_bytes()
    with _client(tmp_path) as c:
        r = c.post(
            "/api/services/web/lockfile?format=npm&filename=package-lock.json",
            content=body,
            headers=OCTET,
        )
        assert r.status_code == 200, r.text
        assert r.json()["service"] == "web" and r.json()["unchanged"] is False
        again = c.post("/api/services/web/lockfile?format=npm", content=body, headers=OCTET)
        assert again.json()["unchanged"] is True
        assert [s["name"] for s in c.get("/api/services").json()] == ["web"]


def test_upload_rejects_oversize_before_parsing(tmp_path: Path) -> None:
    with _client(tmp_path) as c:
        r = c.post(
            "/api/services/web/lockfile?format=npm",
            content=b"x" * (MAX_UPLOAD_BYTES + 1),
            headers=OCTET,
        )
        assert r.status_code == 413
        assert r.json()["error"]["code"] == "file_too_large"


def test_upload_read_only_returns_403(tmp_path: Path) -> None:
    with _client(tmp_path, read_only=True) as c:
        r = c.post("/api/services/web/lockfile?format=npm", content=b"{}", headers=OCTET)
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "read_only"


@pytest.mark.parametrize("name", ["..", "a b", "x" * 65, "a%2Fb"])
def test_upload_rejects_bad_service_name(tmp_path: Path, name: str) -> None:
    with _client(tmp_path) as c:
        r = c.post(f"/api/services/{name}/lockfile?format=npm", content=b"{}", headers=OCTET)
        assert r.status_code in (404, 422)
        assert "error" in r.json()


@pytest.mark.parametrize("filename", ["../x", "/etc/passwd", "a\\b", "a\x00b"])
def test_upload_rejects_traversal_filename(tmp_path: Path, filename: str) -> None:
    with _client(tmp_path) as c:
        r = c.post(
            "/api/services/web/lockfile",
            params={"format": "npm", "filename": filename},
            content=b"{}",
            headers=OCTET,
        )
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "validation_error"


def test_upload_requires_octet_stream_and_reports_invalid_lockfile(tmp_path: Path) -> None:
    with _client(tmp_path) as c:
        assert (
            c.post(
                "/api/services/web/lockfile?format=npm",
                content=b"{}",
                headers={"content-type": "text/plain"},
            ).status_code
            == 415
        )
        bad = c.post("/api/services/web/lockfile?format=npm", content=b"{not json", headers=OCTET)
        assert bad.status_code == 422
        assert bad.json()["error"]["code"] == "invalid_lockfile"
        body = bad.text
        assert "Traceback" not in body and 'File "' not in body and "{not json" not in body
        assert c.get("/api/services").json() == []


def test_cors_allows_listed_origin_only(tmp_path: Path) -> None:
    with _client(tmp_path) as c:
        pre = {"Access-Control-Request-Method": "GET"}
        ok = c.options("/api/health", headers={"Origin": "http://localhost:5173", **pre})
        assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
        bad = c.options("/api/health", headers={"Origin": "http://evil.example", **pre})
        assert "access-control-allow-origin" not in bad.headers


def test_log_line_is_json_with_required_fields() -> None:
    token = request_id.set("abc123")
    try:
        record = logging.LogRecord(
            "blast_radius", logging.INFO, __file__, 1, "import %s", ("web\x1b[31m",), None
        )
        line = json.loads(JsonFormatter().format(record))
    finally:
        request_id.reset(token)
    assert {"ts", "level", "event", "request_id"} <= line.keys()
    assert line["request_id"] == "abc123"
    assert "\x1b" not in line["event"]


def test_response_carries_request_id(tmp_path: Path) -> None:
    with _client(tmp_path) as c:
        assert len(c.get("/api/health").headers["x-request-id"]) == 12


# Feature: core-product, Property 24: Path-traversal inputs never reach the file system
@given(st.text(max_size=40))
def test_filename_check_never_accepts_traversal(name: str) -> None:
    try:
        accepted = check_display_filename(name)
    except ApiError:
        return
    assert accepted is not None
    assert (
        ".." not in accepted
        and "/" not in accepted
        and "\\" not in accepted
        and "\x00" not in accepted
    )


# Feature: core-product, Property 25: Log sanitization removes control characters and keeps everything else  # noqa: E501
@given(st.text(max_size=60))
def test_sanitize_strips_control_characters(value: str) -> None:
    out = sanitize(value)
    assert not any(ord(c) < 32 or ord(c) == 127 for c in out)
    if not any(ord(c) < 32 or ord(c) == 127 for c in value):
        assert out == value


def test_no_cypher_built_from_strings_in_db_layer() -> None:
    """Every execute() in db/ takes a name or constant, never an f-string, %, .format or + (Req 6.7)."""  # noqa: E501
    offenders = []
    for path in (SRC / "db").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if (
                isinstance(node, ast.Call)
                and getattr(node.func, "attr", None) == "execute"
                and node.args
            ):
                q = node.args[0]
                built = isinstance(q, (ast.JoinedStr, ast.BinOp)) or (
                    isinstance(q, ast.Call) and getattr(q.func, "attr", None) == "format"
                )
                if built:
                    offenders.append(f"{path.name}:{node.lineno}")
    assert offenders == []


def test_no_secrets_or_env_files_tracked() -> None:
    root = Path(__file__).parents[3]
    import subprocess

    tracked = subprocess.run(
        ["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True
    ).stdout.split()
    assert not [f for f in tracked if Path(f).name.startswith(".env") and f != ".env.example"]
    assert not [f for f in tracked if f.endswith((".pem", ".key", "id_rsa"))]


@pytest.mark.parametrize(
    ("url", "status"),
    [
        ("/api/advisories/X/exposure?max_depth=0", 422),
        ("/api/advisories/X/exposure?max_depth=1", 404),
        ("/api/advisories/X/exposure?max_depth=12", 404),
        ("/api/advisories/X/exposure?max_depth=13", 422),
        ("/api/search?q=ab&limit=0", 422),
        ("/api/search?q=ab&limit=1", 200),
        ("/api/search?q=ab&limit=50", 200),
        ("/api/search?q=ab&limit=51", 422),
        ("/api/search?q=a", 422),
        ("/api/search?q=" + "a" * 200, 200),
        ("/api/search?q=" + "a" * 201, 422),
        ("/api/fix-plan?max_depth=13", 422),
    ],
)
def test_request_boundaries(tmp_path: Path, url: str, status: int) -> None:
    with _client(tmp_path) as c:
        r = c.get(url)
        assert r.status_code == status, r.text
        if status >= 400:
            assert set(r.json()["error"]) == {"code", "message", "details"}
