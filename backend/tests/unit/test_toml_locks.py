"""Cargo.lock, uv.lock and poetry.lock parsers (Requirements 2 and 3)."""
from pathlib import Path

import pytest

from blast_radius.ingest.models import DirectRef, ParseError
from blast_radius.ingest.toml_locks import parse_cargo_lock, parse_poetry_lock, parse_uv_lock

FIXTURES = Path(__file__).parents[1] / "fixtures"


def _edges(parsed) -> set[tuple[str, str, str, str]]:
    return {(e.from_name, e.from_version, e.to_name, e.to_version) for e in parsed.edges}


def test_cargo_lock_packages_edges_and_members() -> None:
    p = parse_cargo_lock((FIXTURES / "Cargo.lock").read_bytes())
    assert p.ecosystem == "crates.io" and p.format == "cargo-lock"
    assert len(p.packages) == 6  # one PackageVersion per [[package]], the member included
    assert p.direct == (DirectRef("demo", "0.1.0", False),)
    edges = _edges(p)
    assert ("demo", "0.1.0", "time", "0.1.43") in edges  # "name version" form
    assert ("demo", "0.1.0", "hyper", "0.13.9") in edges  # bare name, one locked version
    assert ("hyper", "0.13.9", "time", "0.2.22") in edges
    assert ("tokio", "0.2.23", "tokio", "0.2.23") not in edges  # self-edge dropped
    assert len(edges) == 7


def test_cargo_lock_reports_entry_index() -> None:
    bad = b'[[package]]\nname = "a"\nversion = "1.0.0"\n\n[[package]]\nname = "b"\n'
    with pytest.raises(ParseError) as err:
        parse_cargo_lock(bad)
    assert err.value.location == "package[1].version"


def test_cargo_lock_ambiguous_bare_dependency() -> None:
    doc = (
        b'[[package]]\nname = "app"\nversion = "0.1.0"\ndependencies = ["time"]\n'
        b'[[package]]\nname = "time"\nversion = "0.1.0"\nsource = "registry+x"\n'
        b'[[package]]\nname = "time"\nversion = "0.2.0"\nsource = "registry+x"\n'
    )
    with pytest.raises(ParseError) as err:
        parse_cargo_lock(doc)
    assert err.value.location == "package[0].dependencies[0]"


@pytest.mark.parametrize("parser", [parse_cargo_lock, parse_uv_lock, parse_poetry_lock])
def test_invalid_toml_reports_line(parser) -> None:
    with pytest.raises(ParseError) as err:
        parser(b'[[package]]\nname = "a"\nversion = \n')
    assert err.value.location == "line 3"
    assert "not valid TOML" in err.value.reason


def test_uv_lock_roots_dev_and_edges() -> None:
    p = parse_uv_lock((FIXTURES / "uv.lock").read_bytes())
    assert p.ecosystem == "PyPI" and p.format == "uv-lock"
    names = {pkg.name for pkg in p.packages}
    assert "demo-app" not in names  # the project itself is the Service, not a package
    assert len(p.packages) == 8
    direct = {(d.name, d.dev) for d in p.direct}
    assert direct == {("requests", False), ("jinja2", False), ("click", False), ("pytest", True)}
    edges = _edges(p)
    assert ("requests", "2.25.1", "urllib3", "1.26.4") in edges
    assert ("jinja2", "2.11.3", "markupsafe", "2.0.1") in edges
    assert len(edges) == 4


def test_poetry_lock_roots_and_skips_unlocked_extras() -> None:
    p = parse_poetry_lock((FIXTURES / "poetry.lock").read_bytes())
    assert p.ecosystem == "PyPI" and p.format == "poetry-lock"
    assert len(p.packages) == 9
    assert {d.name for d in p.direct} == {"flask", "requests"}
    edges = _edges(p)
    assert ("flask", "1.1.2", "jinja2", "2.11.3") in edges  # names normalized
    assert ("jinja2", "2.11.3", "markupsafe", "2.0.1") in edges
    assert not any(e[2] == "python-dotenv" for e in edges)  # optional extra is not locked
    assert len(edges) == 7


def test_real_seed_cargo_lock_parses() -> None:
    seed = Path(__file__).parents[3] / "data" / "seeds" / "zola" / "Cargo.lock"
    p = parse_cargo_lock(seed.read_bytes())
    assert len(p.packages) == 300
    assert p.direct and len(p.edges) > 500
