"""Documentation matches the code and the committed store (Requirements 6.8, 21)."""

import json
import re
import shutil
import tomllib
from pathlib import Path

import relate

from blast_radius.db.cypher import EXPOSURE_FOR_ADVISORY

ROOT = Path(__file__).resolve().parents[3]
README = (ROOT / "README.md").read_text()
NOTICES = (ROOT / "THIRD_PARTY_NOTICES").read_text()


def test_readme_sections_and_setup_length() -> None:
    for heading in (
        "## Use case",
        "## How it uses Relate",
        "## Setup and run",
        "## Where the data lives",
        "## Limitations",
        "## Demo video",
        "## Claims and verification",
        "## License",
    ):
        assert heading in README, heading
    assert "Mode: single file" in README
    assert "no LLM" in README.lower() or "no llm" in README.lower()
    setup = README.split("## Setup and run", 1)[1]
    block = re.search(r"```bash\n(.*?)```", setup, re.S)
    assert block
    commands = [
        line for line in block.group(1).splitlines() if line.strip() and not line.startswith("#")
    ]
    assert len(commands) <= 6


def test_readme_links_resolve() -> None:
    for target in re.findall(
        r"\]\(((?:docs|data|frontend|backend)/[^)#]+|[A-Z_]+(?:\.md)?|\.env\.example)\)", README
    ):
        assert (ROOT / target).exists(), target


def test_license_and_notices() -> None:
    assert (ROOT / "LICENSE").read_text().startswith("MIT License")
    assert "OSV" in NOTICES and "CC-BY 4.0" in NOTICES


def test_every_direct_dependency_and_seed_is_in_notices() -> None:
    pyproject = tomllib.loads((ROOT / "backend" / "pyproject.toml").read_text())
    names = [re.split(r"[<>=\[ ;]", d, maxsplit=1)[0] for d in pyproject["project"]["dependencies"]]
    for group in pyproject.get("dependency-groups", {}).values():
        names += [re.split(r"[<>=\[ ;]", d, maxsplit=1)[0] for d in group if isinstance(d, str)]
    pkg = json.loads((ROOT / "frontend" / "package.json").read_text())
    names += list(pkg.get("dependencies", {})) + list(pkg.get("devDependencies", {}))
    missing = [n for n in names if f"- {n} " not in NOTICES]
    assert missing == []
    manifest = json.loads((ROOT / "data" / "seeds" / "manifest.json").read_text())
    assert manifest["projects"]
    for entry in manifest["projects"]:
        assert entry["commit_sha"] in NOTICES, entry["project"]


def test_data_model_lists_every_label_and_type(tmp_path: Path) -> None:
    doc = (ROOT / "docs" / "data-model.md").read_text()
    copy = tmp_path / "demo.rl"
    shutil.copyfile(ROOT / "data" / "demo.rl", copy)
    conn = relate.connect(str(copy), read_only=True)
    try:
        labels = {
            r["k"] for r in conn.execute("MATCH (n) RETURN DISTINCT labels(n)[0] AS k").fetchall()
        }
        types = {
            r["k"] for r in conn.execute("MATCH ()-[r]->() RETURN DISTINCT type(r) AS k").fetchall()
        }
    finally:
        conn.close()
    for name in labels | types:
        assert f"`{name}`" in doc, name


def test_demo_script_advisories_exist_and_expose_services(tmp_path: Path) -> None:
    script = (ROOT / "docs" / "demo-script.md").read_text()
    ids = sorted(set(re.findall(r"\bGHSA-[0-9a-z]{4}-[0-9a-z]{4}-[0-9a-z]{4}\b", script)))
    assert ids
    copy = tmp_path / "demo.rl"
    shutil.copyfile(ROOT / "data" / "demo.rl", copy)
    conn = relate.connect(str(copy), read_only=True)
    try:
        services = {
            r["name"] for r in conn.execute("MATCH (s:Service) RETURN s.name AS name").fetchall()
        }
        for adv in ids:
            rows = conn.execute(EXPOSURE_FOR_ADVISORY, {"id": adv, "maxlen": 13}).fetchall()
            assert rows, f"{adv} exposes no service"
    finally:
        conn.close()
    for name in ("couchdb-fauxton", "nodegoat", "pdfjs", "defectdojo"):
        assert name in script and name in services
