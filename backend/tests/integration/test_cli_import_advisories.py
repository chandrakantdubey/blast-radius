"""CLI ``import-advisories`` against a real scratch store (Requirements 4.2, 4.7, 4.9)."""

import asyncio
import json
import subprocess
import sys
from pathlib import Path

from blast_radius.db.repo import Repository, StoreCounts

BACKEND = Path(__file__).resolve().parents[2]


def _run(store: Path, directory: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "blast_radius", "import-advisories",
         "--store", str(store), "--dir", str(directory)],
        capture_output=True, text=True, cwd=BACKEND, check=False,
    )  # fmt: skip


def _counts(store: Path) -> StoreCounts:
    async def go() -> StoreCounts:
        repo = await Repository.open(str(store))
        try:
            return await repo.counts()
        finally:
            await repo.close()

    return asyncio.run(go())


def test_import_advisories_twice_is_identical_and_idempotent(tmp_path: Path) -> None:
    osv = tmp_path / "osv"
    (osv / "npm").mkdir(parents=True)
    good = {
        "id": "GHSA-test-0001",
        "modified": "2024-01-01T00:00:00Z",
        "summary": "bad",
        "affected": [
            {
                "package": {"ecosystem": "npm", "name": "left-pad"},
                "ranges": [
                    {"type": "SEMVER", "events": [{"introduced": "0"}, {"fixed": "1.3.0"}]}
                ],
            }
        ],
    }
    (osv / "npm" / "GHSA-test-0001.json").write_text(json.dumps(good))
    (osv / "npm" / "bad.json").write_text(json.dumps({"modified": "x", "affected": []}))
    store = tmp_path / "s.rl"

    first = _run(store, osv)
    assert first.returncode == 0, first.stderr
    counts_after_first = _counts(store)
    second = _run(store, osv)

    assert second.returncode == 0, second.stderr
    assert first.stdout == second.stdout
    assert "imported: 1" in first.stdout
    assert "skipped: 1" in first.stdout
    assert "bad.json" in first.stdout
    assert _counts(store) == counts_after_first


def test_missing_directory_exits_2(tmp_path: Path) -> None:
    result = _run(tmp_path / "s.rl", tmp_path / "nope")
    assert result.returncode == 2
    assert "not found" in result.stderr
