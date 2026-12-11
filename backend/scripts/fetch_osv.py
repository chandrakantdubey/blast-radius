"""Fetch the OSV snapshot for the seed lockfiles (Requirement 4.1).

This is the only network code in the project. It is run once by a developer and never at runtime.
It parses every seed lockfile in ``data/seeds``, asks api.osv.dev which advisories affect each
exact (ecosystem, name, version), downloads each advisory record, and writes
``data/osv/<ecosystem>/<id>.json`` plus ``data/osv/manifest.json`` (retrieval date, source URL,
license, and sha256 per file).

Run from ``backend/``: ``uv run python scripts/fetch_osv.py``
"""
import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

from blast_radius.ingest.npm_lock import parse_package_lock
from blast_radius.ingest.pip_requirements import parse_requirements
from blast_radius.ingest.toml_locks import parse_cargo_lock, parse_poetry_lock, parse_uv_lock

ROOT = Path(__file__).resolve().parents[2]
SEEDS = ROOT / "data" / "seeds"
OUT = ROOT / "data" / "osv"
API = "https://api.osv.dev"
BATCH_SIZE = 500
ECOSYSTEMS = {"npm": "npm", "pypi": "PyPI", "crates.io": "crates.io"}
PARSERS = {
    "npm-lock": parse_package_lock,
    "pip": parse_requirements,
    "cargo-lock": parse_cargo_lock,
    "uv-lock": parse_uv_lock,
    "poetry-lock": parse_poetry_lock,
}
LICENSE_NOTE = (
    "OSV.dev aggregates open source vulnerability records. GitHub Advisory Database records are "
    "licensed CC-BY 4.0 (https://github.com/github/advisory-database); other sources keep their "
    "own licenses (https://google.github.io/osv.dev/data/#license)."
)


def _request(path: str, body: dict | None = None) -> dict:
    url = f"{API}{path}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST" if data else "GET",
    )
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310 (fixed https host)
                return json.loads(resp.read())
        except (urllib.error.URLError, TimeoutError):
            if attempt == 3:
                raise
            time.sleep(2**attempt)
    raise AssertionError("unreachable")


def seed_package_versions() -> list[tuple[str, str, str]]:
    """Return sorted unique (osv_ecosystem, name, version) from every seed lockfile."""
    manifest = json.loads((SEEDS / "manifest.json").read_text())
    found: set[tuple[str, str, str]] = set()
    for project in manifest["projects"]:
        raw = (SEEDS / project["project"] / project["file"]).read_bytes()
        parsed = PARSERS[project["format"]](raw)
        eco = ECOSYSTEMS[parsed.ecosystem.lower()]
        found.update((eco, p.name, p.version) for p in parsed.packages)
    return sorted(found)


def find_vuln_ids(targets: list[tuple[str, str, str]]) -> dict[str, set[str]]:
    """Query /v1/querybatch (following page tokens); return {osv_ecosystem: {vuln ids}}."""
    ids: dict[str, set[str]] = {}
    for start in range(0, len(targets), BATCH_SIZE):
        pending = [(t, None) for t in targets[start : start + BATCH_SIZE]]
        while pending:
            queries = []
            for (eco, name, version), token in pending:
                q: dict = {"package": {"name": name, "ecosystem": eco}, "version": version}
                if token:
                    q["page_token"] = token
                queries.append(q)
            results = _request("/v1/querybatch", {"queries": queries})["results"]
            nxt = []
            for (target, _), res in zip(pending, results, strict=True):
                ids.setdefault(target[0], set()).update(v["id"] for v in res.get("vulns", []))
                if res.get("next_page_token"):
                    nxt.append((target, res["next_page_token"]))
            pending = nxt
    return ids




def main() -> int:
    # Records already in the snapshot are kept as they are unless --refresh is given, so adding a
    # seed does not silently change advisories the committed store was built from.
    refresh = "--refresh" in sys.argv[1:]
    old_manifest = OUT / "manifest.json"
    previous = (
        {f["file"]: f for f in json.loads(old_manifest.read_text())["files"]}
        if old_manifest.is_file() and not refresh
        else {}
    )
    only = None
    if "--only" in sys.argv[1:]:
        only = sys.argv[sys.argv.index("--only") + 1]
    targets = seed_package_versions()
    if only:
        targets = [t for t in targets if t[0] == only]
    print(f"{len(targets)} seed package versions", file=sys.stderr)
    ids = find_vuln_ids(targets)
    retrieved = datetime.now(UTC).strftime("%Y-%m-%d")
    files = []
    seen: dict[str, str] = {}
    for eco in sorted(ids):
        for vid in sorted(ids[eco]):
            if vid in seen:  # same advisory found under two ecosystems: keep the first copy
                continue
            seen[vid] = eco
            path = OUT / eco / f"{vid}.json"
            kept = previous.get(f"{eco}/{vid}.json")
            if kept and path.is_file():
                files.append(kept)
                continue
            record = _request(f"/v1/vulns/{vid}")
            path.parent.mkdir(parents=True, exist_ok=True)
            text = json.dumps(record, indent=2, sort_keys=True, ensure_ascii=False)
            data = (text + "\n").encode()
            path.write_bytes(data)
            files.append(
                {
                    "ecosystem": eco,
                    "id": vid,
                    "file": f"{eco}/{vid}.json",
                    "source_url": f"{API}/v1/vulns/{vid}",
                    "retrieved": retrieved,
                    "sha256": hashlib.sha256(data).hexdigest(),
                }
            )
    if only:  # keep every record of the other ecosystems untouched
        files = [f for f in previous.values() if f["ecosystem"] != only] + files
        files.sort(key=lambda f: (f["ecosystem"], f["id"]))
    manifest = {
        "retrieved": max(f["retrieved"] for f in files) if files else retrieved,
        "source": "OSV.dev",
        "source_url": API,
        "query_url": f"{API}/v1/querybatch",
        "license": LICENSE_NOTE,
        "queried_package_versions": len(targets)
        + (json.loads(old_manifest.read_text()).get("queried_package_versions", 0) if only else 0),
        "files": files,
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"wrote {len(files)} advisories to {OUT}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
