"""Seed lockfiles plus the OSV snapshot must give the demo enough exposure (Requirement 13.4)."""

import asyncio
import json
from pathlib import Path

from blast_radius.db.repo import Repository
from blast_radius.ingest.pipeline import MANIFEST_FORMATS, import_advisories, import_lockfile

ROOT = Path(__file__).resolve().parents[3]
SEEDS = ROOT / "data" / "seeds"
OSV = ROOT / "data" / "osv"
MIN_EXPOSED = 10
MIN_SHARED = 2


def _met(exposure: dict[str, set[str]]) -> bool:
    shared = sum(1 for s in exposure.values() if len(s) >= 2)
    return len(exposure) >= MIN_EXPOSED and shared >= MIN_SHARED


async def measure(store: Path, *, stop_early: bool = True) -> dict[str, set[str]]:
    """Import every seed and the snapshot; map each exposed Advisory id to its Service names."""
    repo = await Repository.open(str(store))
    try:
        await repo.ensure_schema()
        manifest = json.loads((SEEDS / "manifest.json").read_text())
        for p in manifest["projects"]:
            fmt = MANIFEST_FORMATS[p["format"]]
            data = (SEEDS / p["project"] / p["file"]).read_bytes()
            await import_lockfile(
                repo, p["project"], fmt, data, file_name=p["file"],
                imported_at="2026-12-11T00:00:00Z",
            )  # fmt: skip
        await import_advisories(repo, OSV, imported_at="2026-12-11T00:00:00Z")

        def advisory_ids(conn):
            cur = conn.cursor()
            cur.execute(
                "MATCH (a:Advisory)-[:AFFECTS]->(:PackageVersion) RETURN DISTINCT a.id AS id"
            )
            return sorted(row["id"] for row in cur.fetchall())

        exposure: dict[str, set[str]] = {}
        for adv in await repo.run(advisory_ids):
            rows = await repo.exposure_for_advisory(adv, timeout=120.0)
            if rows:
                exposure[adv] = {r["service"] for r in rows}
            # Q-R1 costs about 0.4 s per advisory here; stop once both thresholds are proven.
            # Set stop_early=False to count every advisory (about 6 minutes on 812 advisories).
            if stop_early and _met(exposure):
                break
        return exposure
    finally:
        await repo.close()


def test_seed_coverage_meets_requirement_13_4(tmp_path: Path) -> None:
    exposure = asyncio.run(measure(tmp_path / "scratch.rl"))
    shared = {a: s for a, s in exposure.items() if len(s) >= 2}
    assert len(exposure) >= MIN_EXPOSED
    assert len(shared) >= MIN_SHARED


def test_third_party_notices_credit_osv_and_cc_by() -> None:
    text = (ROOT / "THIRD_PARTY_NOTICES").read_text()
    assert "OSV" in text
    assert "CC-BY 4.0" in text
