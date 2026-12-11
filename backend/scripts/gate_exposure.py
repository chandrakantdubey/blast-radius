# ruff: noqa: E501  (long Markdown template lines)
"""Hour-3 benchmark gate: time Q-R1 on the largest real seed lockfile (Requirement 7.7).

Imports the largest seed npm lockfile into a temp store, attaches a test Advisory to the five
deepest package versions, times ``exposure_for_advisory`` (5 warm-up, 30 measured runs) and
writes ``docs/benchmark-gate.md``. Always exits 0 when the measurement completes; the pass or
fallback outcome is written to the document.

Run from ``backend/``: ``uv run python scripts/gate_exposure.py``
"""

import asyncio
import json
import math
import platform
import statistics
import subprocess
import tempfile
import time
from collections import deque
from datetime import UTC, datetime
from pathlib import Path

import relate

from blast_radius.db.repo import Repository
from blast_radius.ingest.models import ParsedLockfile
from blast_radius.ingest.npm_lock import parse_package_lock
from blast_radius.ingest.pipeline import import_lockfile

ROOT = Path(__file__).resolve().parents[2]
SEEDS = ROOT / "data" / "seeds"
OUT = ROOT / "docs" / "benchmark-gate.md"
THRESHOLD_S = 0.25
WARMUP = 5
RUNS = 30
DEEPEST = 5
ADVISORY_ID = "GATE-TEST-0001"
QUERY_TIMEOUT_S = 60.0


def vkey(name: str, version: str) -> str:
    return f"npm:{name}@{version}"


def depths(parsed: ParsedLockfile) -> dict[str, int]:
    """Shortest distance (edges from the Service) to each package version, by BFS."""
    adj: dict[str, list[str]] = {}
    for e in parsed.edges:
        adj.setdefault(vkey(e.from_name, e.from_version), []).append(vkey(e.to_name, e.to_version))
    dist = {vkey(d.name, d.version): 1 for d in parsed.direct}
    queue = deque(dist)
    while queue:
        cur = queue.popleft()
        for nxt in adj.get(cur, ()):
            if nxt not in dist:
                dist[nxt] = dist[cur] + 1
                queue.append(nxt)
    return dist


def percentile(sorted_values: list[float], q: float) -> float:
    """Nearest-rank percentile."""
    return sorted_values[max(0, math.ceil(q * len(sorted_values)) - 1)]


def machine() -> str:
    cpu = "unknown CPU"
    for line in Path("/proc/cpuinfo").read_text().splitlines():
        if line.startswith("model name"):
            cpu = line.split(":", 1)[1].strip()
            break
    mem_kb = next(
        (int(ln.split()[1]) for ln in Path("/proc/meminfo").read_text().splitlines()
         if ln.startswith("MemTotal")),
        0,
    )
    os_name = platform.platform()
    try:
        os_name = subprocess.run(
            ["sh", "-c", ". /etc/os-release && echo $PRETTY_NAME"],
            capture_output=True, text=True, check=True,
        ).stdout.strip() + f", kernel {platform.release()}"
    except (OSError, subprocess.CalledProcessError):
        pass
    cores = len(__import__("os").sched_getaffinity(0))
    return (
        f"{cpu}, {cores} logical cores, {mem_kb / 1024 / 1024:.1f} GiB RAM, {os_name}, "
        f"Python {platform.python_version()}, relate-db {relate.__version__}"
    )


def largest_seed() -> tuple[str, bytes, ParsedLockfile]:
    best: tuple[str, bytes, ParsedLockfile] | None = None
    for project in json.loads((SEEDS / "manifest.json").read_text())["projects"]:
        if project["format"] != "npm-lock":
            continue
        data = (SEEDS / project["project"] / project["file"]).read_bytes()
        parsed = parse_package_lock(data, project["file"])
        if best is None or len(parsed.packages) > len(best[2].packages):
            best = (project["project"], data, parsed)
    if best is None:
        raise SystemExit("no npm seed lockfile found")
    return best


async def measure() -> dict:
    project, data, parsed = largest_seed()
    dist = depths(parsed)
    deepest = sorted(dist, key=lambda k: (-dist[k], k))[:DEEPEST]
    with tempfile.TemporaryDirectory() as tmp:
        repo = await Repository.open(str(Path(tmp) / "gate.rl"))
        try:
            await repo.ensure_schema()
            t0 = time.perf_counter()
            await import_lockfile(repo, project, "npm", data, imported_at="2026-12-11T00:00:00Z")
            import_s = time.perf_counter() - t0
            await repo.attach_gate_advisory(ADVISORY_ID, "Benchmark gate test advisory", deepest)
            rows = await repo.exposure_for_advisory(ADVISORY_ID, timeout=QUERY_TIMEOUT_S)
            for _ in range(WARMUP):
                await repo.exposure_for_advisory(ADVISORY_ID, timeout=QUERY_TIMEOUT_S)
            times: list[float] = []
            for _ in range(RUNS):
                t = time.perf_counter()
                await repo.exposure_for_advisory(ADVISORY_ID, timeout=QUERY_TIMEOUT_S)
                times.append(time.perf_counter() - t)
        finally:
            await repo.close()
    times.sort()
    return {
        "project": project,
        "package_versions": len(parsed.packages),
        "edges": len(parsed.edges),
        "direct": len(parsed.direct),
        "max_depth": max(dist.values()),
        "deepest": [(k, dist[k]) for k in deepest],
        "rows": len(rows),
        "import_s": import_s,
        "min": times[0],
        "p50": statistics.median(times),
        "p95": percentile(times, 0.95),
        "max": times[-1],
    }


def render(r: dict, machine_desc: str) -> str:
    passed = r["p95"] < THRESHOLD_S
    verdict = (
        f"PASS: p95 {r['p95']:.3f} s is below {THRESHOLD_S} s. Continue as designed."
        if passed
        else f"FALLBACK: p95 {r['p95']:.3f} s is not below {THRESHOLD_S} s. Apply the "
        "risk-register fallback before task 6."
    )
    deepest = "\n".join(f"  - `{k}` (depth {d})" for k, d in r["deepest"])
    return f"""# Benchmark gate: Q-R1 on a real lockfile

Generated by `backend/scripts/gate_exposure.py` on {datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")}.
Requirement 7.7 (early check at the end of task 4).

## Setup

- Machine: {machine_desc}
- Seed project: `{r["project"]}` (largest seed npm lockfile by package versions)
- Dataset: {r["package_versions"]} package versions, {r["edges"]} dependency edges, {r["direct"]} direct dependencies, longest shortest-path depth {r["max_depth"]}
- Import time into a fresh file store: {r["import_s"]:.2f} s
- Test advisory `{ADVISORY_ID}` with `AFFECTS` edges to the {DEEPEST} deepest package versions:
{deepest}
- Query: Q-R1 `exposure_for_advisory` (anchored `shortestPath`, `via` predicate, `maxlen` 13), rows returned: {r["rows"]}
- Method: {WARMUP} warm-up runs, then {RUNS} measured runs, timed around the repository call (includes the worker queue hop)

## Result

| Metric | Seconds |
|---|---|
| min | {r["min"]:.4f} |
| p50 | {r["p50"]:.4f} |
| p95 (nearest rank) | {r["p95"]:.4f} |
| max | {r["max"]:.4f} |

## Decision rule

p95 below {THRESHOLD_S} s continues as designed. Otherwise apply the risk-register fallback before
task 6: compute reachability per service from direct dependencies with `*0..N {{via}}` and
`DISTINCT`, and cap seeds at 1,500 package versions.

**{verdict}**
"""


def main() -> None:
    result = asyncio.run(measure())
    text = render(result, machine())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text)
    print(text)


if __name__ == "__main__":
    main()
