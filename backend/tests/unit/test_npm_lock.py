import json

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
