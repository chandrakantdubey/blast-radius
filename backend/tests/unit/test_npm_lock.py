import json
from pathlib import Path

import pytest

from blast_radius.ingest.models import DirectRef, ParsedEdge, ParsedPackage, ParseError
from blast_radius.ingest.npm_lock import parse_package_lock


def _lock(packages: dict, version: int = 3) -> bytes:
    return json.dumps({"lockfileVersion": version, "packages": packages}).encode()


NESTED = {
    "": {"dependencies": {"a": "^1", "b": "^1"}, "devDependencies": {"d": "^1", "a": "^1"}},
    "node_modules/a": {"version": "1.0.0", "dependencies": {"c": "^1", "a": "*"}},
    "node_modules/b": {"version": "1.0.0", "dependencies": {"c": "^2", "opt": "*"}},
    "node_modules/b/node_modules/c": {"version": "2.0.0"},
    "node_modules/c": {"version": "1.0.0"},
    "node_modules/d": {"version": "1.0.0"},
    "node_modules/lnk": {"link": True, "resolved": "x"},
    "node_modules/nov": {},
    "node_modules/alias": {"name": "real", "version": "3.0.0"},
}


def test_nested_copies_are_distinct_package_versions():
    parsed = parse_package_lock(_lock(NESTED))
    assert parsed.ecosystem == "npm" and parsed.format == "npm-lock"
    assert ParsedPackage("c", "1.0.0") in parsed.packages
    assert ParsedPackage("c", "2.0.0") in parsed.packages
    assert ParsedPackage("real", "3.0.0") in parsed.packages
    assert len(parsed.packages) == 6  # a, b, c@1, c@2, d, real
    assert set(parsed.edges) == {
        ParsedEdge("a", "1.0.0", "c", "1.0.0"),
        ParsedEdge("b", "1.0.0", "c", "2.0.0"),
    }
    assert set(parsed.direct) == {
        DirectRef("a", "1.0.0", False),
        DirectRef("b", "1.0.0", False),
        DirectRef("d", "1.0.0", True),
    }


def test_v2_accepted_and_bad_versions_rejected():
    assert parse_package_lock(_lock({}, 2)).packages == ()
    with pytest.raises(ParseError) as e:
        parse_package_lock(_lock({}, 1), "x.json")
    assert (e.value.file_name, e.value.location) == ("x.json", "lockfileVersion")


@pytest.mark.parametrize("body", [b'{"lockfileVersion": 3', b"[]", b'{"lockfileVersion": 3}'])
def test_invalid_documents_raise_parse_error(body):
    with pytest.raises(ParseError) as e:
        parse_package_lock(body)
    assert e.value.location and e.value.reason


def test_deep_nesting_is_rejected():
    key = "node_modules/a" + "/node_modules/a" * 100
    with pytest.raises(ParseError):
        parse_package_lock(_lock({key: {"version": "1.0.0"}}))
    with pytest.raises(ParseError):
        parse_package_lock(b"[" * 100000 + b"]" * 100000)


FIXTURES = Path(__file__).parent.parent / "fixtures"


def test_real_shaped_lockfile_fixture():
    parsed = parse_package_lock((FIXTURES / "package-lock.v3.json").read_bytes())
    names = {(p.name, p.version) for p in parsed.packages}
    # nested copies at two versions, alias under its real name, link entry skipped
    assert {("debug", "4.3.4"), ("debug", "2.6.9"), ("ms", "2.0.0"), ("ms", "2.1.2")} <= names
    assert ("strip-ansi", "6.0.1") in names and not any(n == "strip" for n, _ in names)
    assert not any(d.name == "local-lib" for d in parsed.direct)  # link entry is not a package
    edges = set(parsed.edges)
    # nearest node_modules wins for nested copies; optional and peer deps are edges
    assert ParsedEdge("express", "4.18.2", "debug", "2.6.9") in edges
    assert ParsedEdge("debug", "2.6.9", "ms", "2.0.0") in edges
    assert ParsedEdge("debug", "4.3.4", "ms", "2.1.2") in edges
    assert ParsedEdge("express", "4.18.2", "ms", "2.0.0") in edges  # peer, nested copy wins
    assert ParsedEdge("strip-ansi", "6.0.1", "ansi-regex", "5.0.1") in edges
    # a dependency cycle is kept as two edges, with no self-edges
    assert ParsedEdge("jest", "29.0.0", "jest-cli", "29.0.0") in edges
    assert ParsedEdge("jest-cli", "29.0.0", "jest", "29.0.0") in edges
    assert all((e.from_name, e.from_version) != (e.to_name, e.to_version) for e in edges)
    assert set(parsed.direct) == {
        DirectRef("express", "4.18.2", False),
        DirectRef("strip-ansi", "6.0.1", False),
        DirectRef("jest", "29.0.0", True),
        DirectRef("fsevents", "2.3.2", False),
    }
