"""Check the hackathon submission requirements that can be checked locally (docs/submission.md).

Usage (from backend/): uv run python scripts/check_submission.py
Exit 0 when every required check passes. The demo video link is reported as PENDING until added.
"""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPO = "chandrakantdubey/blast-radius"
REQUIRED = [
    "README.md",
    "LICENSE",
    "THIRD_PARTY_NOTICES",
    "docs/ai-disclosure.md",
    "docs/data-model.md",
    "docs/demo-script.md",
    "data/seeds/manifest.json",
    "data/osv/manifest.json",
    "data/demo.rl",
]
CONTEST_START = "2026-11-11"


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout


def main() -> int:
    failures: list[str] = []
    pending: list[str] = []

    def check(ok: bool, label: str) -> None:
        print(f"{'ok  ' if ok else 'FAIL'} {label}")
        if not ok:
            failures.append(label)

    for rel in REQUIRED:
        check((ROOT / rel).is_file(), f"file exists: {rel}")
    tracked = set(git("ls-files").split())
    check("data/demo.rl" in tracked, "data/demo.rl is tracked in git")
    size = (ROOT / "data/demo.rl").stat().st_size
    check(size < 100 * 1024 * 1024, f"data/demo.rl under 100 MB ({size / 1e6:.1f} MB)")
    check((ROOT / "LICENSE").read_text().startswith("MIT License"), "LICENSE is MIT")
    env_files = [f for f in tracked if Path(f).name.startswith(".env") and f != ".env.example"]
    check(not env_files, "no .env files tracked")
    check(not [f for f in tracked if f.endswith((".pem", ".key"))], "no key material tracked")
    first = git("log", "--reverse", "--format=%cI").split()[0][:10]
    check(first >= CONTEST_START, f"first commit {first} is on or after {CONTEST_START}")

    readme = (ROOT / "README.md").read_text()
    for heading in (
        "## Use case",
        "## How it uses Relate",
        "## Setup and run",
        "## Where the data lives",
    ):
        check(heading in readme, f"README has '{heading}'")
    check("Mode: single file" in readme, "README states the store mode")
    video = re.search(r"## Demo video\n+(.*)", readme)
    if video and re.search(r"https?://", video.group(1)):
        print("ok   demo video link in README")
    else:
        print("PENDING demo video link in README")
        pending.append("demo video link")

    if shutil.which("gh"):
        out = subprocess.run(
            ["gh", "repo", "view", REPO, "--json", "visibility,repositoryTopics"],
            capture_output=True,
            text=True,
        )
        if out.returncode == 0:
            info = json.loads(out.stdout)
            topics = {t["name"] for t in info.get("repositoryTopics") or []}
            check(info.get("visibility") == "PUBLIC", "repository is public")
            check("relate" in topics, "topic 'relate' set")
            check("relate-neo4j-hackathon" in topics, "topic 'relate-neo4j-hackathon' set")
        else:
            print("skip GitHub checks (gh could not read the repository)")
    else:
        print("skip GitHub checks (gh not installed)")

    print()
    if failures:
        print(f"{len(failures)} check(s) failed")
        return 1
    print("all required checks passed" + (f"; pending: {', '.join(pending)}" if pending else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
