"""Run every query documented in docs/judge-queries.md against a copy of the Demo_Store."""
import re
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
DOC = ROOT / "docs" / "judge-queries.md"
DEMO = ROOT / "data" / "demo.rl"
RELATE = shutil.which("relate") or str(Path.home() / ".local" / "bin" / "relate")
PAIR = re.compile(r"```bash\n(relate query .*?)\n```\s*```text\n(.*?)```", re.S)

pytestmark = pytest.mark.skipif(
    not (DEMO.exists() and Path(RELATE).exists()), reason="demo store or relate CLI missing"
)


def test_documented_queries_run_and_match(tmp_path: Path) -> None:
    copy = tmp_path / "demo.rl"
    (shutil.copytree if DEMO.is_dir() else shutil.copy2)(DEMO, copy)
    pairs = PAIR.findall(DOC.read_text())
    assert len(pairs) >= 3
    for command, expected in pairs:
        argv = shlex.split(command)
        argv = [RELATE, *argv[1:]]
        argv[argv.index("data/demo.rl")] = str(copy)
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=120, check=False)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip() == expected.strip()
