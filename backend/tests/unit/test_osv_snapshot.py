"""Smoke test: OSV snapshot manifest matches the committed files (Requirement 4.1)."""
import hashlib
import json
from pathlib import Path

OSV = Path(__file__).resolve().parents[3] / "data" / "osv"


def _manifest() -> dict:
    return json.loads((OSV / "manifest.json").read_text())


def test_manifest_has_retrieval_date_and_source_url() -> None:
    m = _manifest()
    assert m["retrieved"] and m["source_url"].startswith("https://api.osv.dev")
    assert m["files"]


def test_every_sha256_matches_and_no_stray_files() -> None:
    files = _manifest()["files"]
    for f in files:
        assert f["retrieved"] and f["source_url"]
        assert hashlib.sha256((OSV / f["file"]).read_bytes()).hexdigest() == f["sha256"], f["file"]
    on_disk = {p.relative_to(OSV).as_posix() for p in OSV.glob("*/*.json")}
    assert on_disk == {f["file"] for f in files}
