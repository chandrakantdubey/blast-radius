"""The benchmark is reproducible: two runs give the same advisories and row counts (Req 20.4)."""

import asyncio
import importlib.util
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location(
    "benchmark", ROOT / "backend" / "scripts" / "benchmark.py"
)
benchmark = importlib.util.module_from_spec(spec)
spec.loader.exec_module(benchmark)  # type: ignore[union-attr]


def test_two_runs_give_same_row_counts(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(benchmark, "ADVISORIES", 4)
    monkeypatch.setattr(benchmark, "WARMUP", 1)
    monkeypatch.setattr(benchmark, "RUNS", 3)
    store = tmp_path / "demo.rl"
    shutil.copyfile(ROOT / "data" / "demo.rl", store)
    first, sizes = asyncio.run(benchmark.measure(store))
    second, _ = asyncio.run(benchmark.measure(store))
    assert [(r["advisory"], r["rows"]) for r in first] == [
        (r["advisory"], r["rows"]) for r in second
    ]
    assert len(first) == 4 and sizes["nodes"] > 0
    report = benchmark.render(first, sizes, store)
    assert "p50" in report and "relate-db" in report and "Python" in report
