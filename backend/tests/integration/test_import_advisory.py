import asyncio
import json
from pathlib import Path

from blast_radius.db.repo import Repository
from blast_radius.ingest.matcher import match_versions, ranges_from_json, ranges_to_json
from blast_radius.ingest.models import AdvisoryMeta
from blast_radius.ingest.osv import validate_osv
from blast_radius.ingest.pipeline import import_advisories, import_lockfile
from blast_radius.versions.ranges import AdvisoryRule, Event, OsvRange

ROOT = Path(__file__).resolve().parents[3]
META = AdvisoryMeta(file_name="a.json", sha256="0" * 64, imported_at="t")


def record(adv_id: str, eco: str, name: str, events: list[dict], **extra) -> dict:
    return {
        "id": adv_id,
        "modified": "2024-01-01T00:00:00Z",
        "summary": "test advisory",
        "affected": [
            {
                "package": {"ecosystem": eco, "name": name},
                "ranges": [{"type": "SEMVER" if eco == "npm" else "ECOSYSTEM", "events": events}],
            }
        ],
        **extra,
    }


def npm_lock() -> bytes:
    return json.dumps(
        {
            "lockfileVersion": 3,
            "packages": {
                "": {"name": "root", "dependencies": {"a": "^1", "b": "^1"}},
                "node_modules/a": {"version": "1.0.0", "dependencies": {"b": "^1"}},
                "node_modules/b": {"version": "1.2.0"},
                "node_modules/a/node_modules/b": {"version": "0.9.0"},
            },
        }
    ).encode()


def run(tmp_path, coro, store="s.rl"):
    async def go():
        repo = await Repository.open(str(tmp_path / store))
        try:
            await repo.ensure_schema()
            return await coro(repo)
        finally:
            await repo.close()

    return asyncio.run(go())


def affects(dump: list[str]) -> list[dict]:
    rows = [json.loads(x)["row"] for x in dump if json.loads(x)["kind"] == "REL"]
    return [r for r in rows if r["t"] == "AFFECTS"]


def test_ranges_json_round_trip():
    ranges = (OsvRange("SEMVER", (Event("introduced", "0"), Event("fixed", "1.2.3"))),)
    assert ranges_from_json(ranges_to_json(ranges)) == ranges
    assert ranges_from_json(None) == ()


def test_match_versions_reports_unparseable_without_matching():
    rule = AdvisoryRule(ranges=(OsvRange("ECOSYSTEM", (Event("introduced", "0"),)),))
    out = match_versions("PyPI", rule, ["1.0", "not-a-version"])
    assert out.matched == ("1.0",)
    assert out.unmatched[0][0] == "not-a-version" and out.unmatched[0][1]


def test_advisory_then_lockfile_equals_lockfile_then_advisory(tmp_path):
    adv = validate_osv(
        record("GHSA-test-0001", "npm", "b", [{"introduced": "0"}, {"fixed": "1.0.0"}],
               aliases=["CVE-1"], database_specific={"severity": "HIGH"})
    )

    async def adv_first(repo):
        await repo.import_advisory(adv, META)
        await import_lockfile(repo, "api", "npm", npm_lock(), imported_at="t")
        return await repo.dump()

    async def lock_first(repo):
        await import_lockfile(repo, "api", "npm", npm_lock(), imported_at="t")
        result = await repo.import_advisory(adv, META)
        assert result.matched == 1
        return await repo.dump()

    d1 = run(tmp_path, adv_first, "a.rl")
    d2 = run(tmp_path, lock_first, "b.rl")
    assert d1 == d2
    edges = [r for r in affects(d1) if r["g"] == "npm:b@0.9.0"]
    assert len(edges) == 1
    assert not [r for r in affects(d1) if r["g"] == "npm:b@1.2.0"]
    pkg = [r for r in affects(d1) if r["g"] == "npm:b"][0]
    assert json.loads(pkg["ranges"])[0]["events"][1] == {"kind": "fixed", "version": "1.0.0"}
    assert pkg["fixed"] == ["1.0.0"]


def test_reimport_advisory_rematches_from_scratch(tmp_path):
    first = validate_osv(record("GHSA-test-0002", "npm", "b", [{"introduced": "0"}]))
    changed = validate_osv(
        record("GHSA-test-0002", "npm", "b", [{"introduced": "0"}, {"fixed": "1.0.0"}])
    )

    async def go(repo):
        await import_lockfile(repo, "api", "npm", npm_lock(), imported_at="t")
        assert (await repo.import_advisory(first, META)).matched == 2
        before = await repo.dump()
        await repo.import_advisory(first, META)
        assert await repo.dump() == before
        assert (await repo.import_advisory(changed, META)).matched == 1
        return (await repo.counts()).relationships

    assert run(tmp_path, go)["AFFECTS"] == 2  # advisory -> package, advisory -> b@0.9.0


def test_unparseable_installed_version_is_reported_and_gets_no_edge(tmp_path):
    adv = validate_osv(record("GHSA-test-0003", "PyPI", "foo", [{"introduced": "0"}]))

    async def go(repo):
        await import_lockfile(repo, "py", "pip", b"foo==not-a-version\nbar==1.0\n")
        result = await repo.import_advisory(adv, META)
        assert result.matched == 0
        assert result.unmatched[0]["version"] == "not-a-version"
        assert result.unmatched[0]["reason"]
        return (await repo.counts()).relationships

    rels = run(tmp_path, go)
    assert rels["AFFECTS"] == 1  # advisory -> package only


def test_lockfile_import_reports_unmatched_and_matches(tmp_path):
    adv = validate_osv(record("GHSA-test-0004", "PyPI", "foo", [{"introduced": "0"}]))

    async def go(repo):
        await repo.import_advisory(adv, META)
        res = await import_lockfile(repo, "py", "pip", b"foo==not-a-version\n")
        assert res.advisory_matches == 0
        assert res.unmatched[0]["version"] == "not-a-version"

    run(tmp_path, go)


def test_import_advisories_continues_past_bad_files(tmp_path):
    d = tmp_path / "osv"
    d.mkdir()
    (d / "good.json").write_text(json.dumps(record("GHSA-g", "npm", "b", [{"introduced": "0"}])))
    (d / "bad.json").write_text(json.dumps({"id": "x", "affected": []}))
    (d / "junk.json").write_text("{")
    (d / "manifest.json").write_text("{}")

    async def go(repo):
        report = await import_advisories(repo, d, imported_at="t")
        again = await import_advisories(repo, d, imported_at="t")
        assert again.imported == report.imported
        return report, await repo.counts()

    report, counts = run(tmp_path, go)
    assert report.imported == ["GHSA-g"]
    fields = {s["file"]: s["field"] for s in report.skipped}
    assert fields == {"bad.json": "modified", "junk.json": "$"}
    assert counts.nodes["Advisory"] == 1


def test_real_snapshot_both_orders_give_equal_dumps(tmp_path):
    lock = (ROOT / "data/seeds/nodegoat/package-lock.json").read_bytes()
    osv_dir = ROOT / "data/osv"

    async def adv_first(repo):
        await import_advisories(repo, osv_dir, imported_at="t")
        await import_lockfile(repo, "nodegoat", "npm", lock, imported_at="t")
        return await repo.dump()

    async def lock_first(repo):
        await import_lockfile(repo, "nodegoat", "npm", lock, imported_at="t")
        await import_advisories(repo, osv_dir, imported_at="t")
        return await repo.dump()

    d1 = run(tmp_path, adv_first, "a.rl")
    d2 = run(tmp_path, lock_first, "b.rl")
    assert d1 == d2
    assert any(r["g"].startswith("npm:") and "@" in r["g"] for r in affects(d1))
