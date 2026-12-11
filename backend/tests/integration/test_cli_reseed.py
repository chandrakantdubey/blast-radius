"""CLI ``reset`` and ``reseed`` against real scratch stores (Requirements 13.5, 13.6, 1.10)."""

import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "blast_radius", *args],
        capture_output=True, text=True, cwd=BACKEND, check=False,
    )  # fmt: skip


def test_reset_creates_empty_store(tmp_path: Path) -> None:
    store = tmp_path / "s.rl"
    store.write_bytes(b"junk")
    result = _run("reset", "--store", str(store))
    assert result.returncode == 0, result.stderr
    assert "nodes: 0" in result.stdout
    assert store.stat().st_size > 4


def test_reseed_twice_gives_same_counts(tmp_path: Path) -> None:
    first = _run("reseed", "--store", str(tmp_path / "a.rl"))
    second = _run("reseed", "--store", str(tmp_path / "b.rl"))
    assert first.returncode == 0, first.stderr
    assert "relationships:" in first.stdout
    assert "Service=5" in first.stdout
    assert first.stdout == second.stdout
