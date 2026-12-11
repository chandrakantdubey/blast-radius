"""Smoke test: seed manifest hashes, licenses and parsed size (Requirements 13.2 to 13.4)."""
import hashlib
import json
from pathlib import Path

from blast_radius.ingest.npm_lock import parse_package_lock
from blast_radius.ingest.pip_requirements import parse_requirements
from blast_radius.ingest.toml_locks import parse_cargo_lock

SEEDS = Path(__file__).resolve().parents[3] / "data" / "seeds"
ALLOWED = {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC"}
PARSERS = {
    "npm-lock": parse_package_lock,
    "pip": parse_requirements,
    "cargo-lock": parse_cargo_lock,
}


def _manifest() -> dict:
    return json.loads((SEEDS / "manifest.json").read_text())


def test_project_count_and_fields() -> None:
    projects = _manifest()["projects"]
    assert 4 <= len(projects) <= 6
    for p in projects:
        for field in ("project", "url", "commit_sha", "license", "retrieved", "sha256"):
            assert p[field]
        assert len(p["commit_sha"]) == 40


def test_sha256_and_license_match() -> None:
    for p in _manifest()["projects"]:
        data = (SEEDS / p["project"] / p["file"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == p["sha256"], p["project"]
        assert p["license"] in ALLOWED, p["project"]


def test_seeds_parse_and_have_enough_package_versions() -> None:
    total = 0
    for p in _manifest()["projects"]:
        data = (SEEDS / p["project"] / p["file"]).read_bytes()
        total += len(PARSERS[p["format"]](data, p["file"]).packages)
    assert total >= 2000
