"""Static checks that Cypher is never built from request values (Requirements 7.4, 7.8)."""
import re
from pathlib import Path

from blast_radius.db import cypher

DB_DIR = Path(cypher.__file__).parent


def test_path_queries_cover_depths_1_to_13_exactly():
    assert sorted(cypher.PATH_QUERIES) == list(range(1, 14))
    for depth, text in cypher.PATH_QUERIES.items():
        assert f"*1..{depth} {{via:$svc}}" in text
        assert "single(m IN nodes(p)" in text
        assert "@" not in text


def test_repo_builds_no_cypher_text():
    src = (DB_DIR / "repo.py").read_text()
    assert not re.search(r"\b(MATCH|MERGE|RETURN|CREATE|UNWIND)\b", src)
    assert not re.search(r"execute\(\s*f[\"']", src)
    for m in re.finditer(r"\.execute\(\s*([^,)]+)", src):
        assert re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*(\[[a-z_]+\])?", m.group(1).strip())


def test_only_template_formatting_in_cypher_module_is_for_constant_depth():
    src = (DB_DIR / "cypher.py").read_text()
    assert src.count(".replace(") == 2  # depth and node map, both module constants
