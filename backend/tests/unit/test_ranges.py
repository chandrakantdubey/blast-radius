"""Hand cases for versions/ranges.py drawn from three OSV record shapes."""

import pytest

from blast_radius.versions.ranges import (
    AdvisoryRule,
    Event,
    OsvRange,
    Verdict,
    compare,
    evaluate,
    lowest_fixed_outside,
)


def rng(kind: str, *events: tuple[str, str]) -> OsvRange:
    return OsvRange(kind, tuple(Event(k, v) for k, v in events))  # type: ignore[arg-type]


# GHSA-35jh-r3h4-6jhm (lodash, npm): introduced 0, fixed 4.17.21.
LODASH = [rng("SEMVER", ("introduced", "0"), ("fixed", "4.17.21"))]
# GHSA-67mh-4wv8-2f99 (esbuild, npm shape): introduced 0, last_affected 0.24.2.
LAST = [rng("SEMVER", ("introduced", "0"), ("last_affected", "0.24.2"))]
# PYSEC-style Django record (PyPI): two disjoint ranges.
DJANGO = [
    rng("ECOSYSTEM", ("introduced", "3.2"), ("fixed", "3.2.14")),
    rng("ECOSYSTEM", ("introduced", "4.0"), ("fixed", "4.0.6")),
]


@pytest.mark.parametrize(
    ("eco", "version", "ranges", "expected"),
    [
        ("npm", "4.17.20", LODASH, Verdict.AFFECTED),
        ("npm", "0.0.1", LODASH, Verdict.AFFECTED),
        ("npm", "4.17.21", LODASH, Verdict.NOT_AFFECTED),
        ("npm", "4.17.21-beta.1", LODASH, Verdict.AFFECTED),
        ("npm", "0.24.2", LAST, Verdict.AFFECTED),
        ("npm", "0.24.3", LAST, Verdict.NOT_AFFECTED),
        ("crates.io", "0.24.2+build", LAST, Verdict.AFFECTED),
        ("PyPI", "3.2", DJANGO, Verdict.AFFECTED),
        ("PyPI", "3.2.13", DJANGO, Verdict.AFFECTED),
        ("PyPI", "3.2.14", DJANGO, Verdict.NOT_AFFECTED),
        ("PyPI", "3.3", DJANGO, Verdict.NOT_AFFECTED),
        ("PyPI", "4.0.5", DJANGO, Verdict.AFFECTED),
        ("PyPI", "3.1", DJANGO, Verdict.NOT_AFFECTED),
        ("PyPI", "1!1.0", DJANGO, Verdict.NOT_AFFECTED),
    ],
)
def test_range_verdicts(eco, version, ranges, expected):
    assert evaluate(eco, version, ranges, [])[0] is expected


def test_unparseable_version_is_unmatched():
    verdict, reason = evaluate("npm", "not-a-version", LODASH, [])
    assert verdict is Verdict.UNMATCHED
    assert reason == 'unparseable version "not-a-version" for npm'


def test_explicit_versions_compare_by_parsed_value():
    assert evaluate("PyPI", "1.0", [], ["1.0.0"])[0] is Verdict.AFFECTED
    assert evaluate("PyPI", "1.1", [], ["1.0.0"])[0] is Verdict.NOT_AFFECTED


def test_unparseable_boundary_range_is_skipped_never_affected():
    bad = [rng("SEMVER", ("introduced", "0"), ("fixed", "oops"))]
    verdict, reason = evaluate("npm", "1.0.0", bad, [])
    assert verdict is Verdict.NOT_AFFECTED
    assert reason is not None and "skipped" in reason


def test_equal_version_event_order():
    # introduced and fixed at the same version: introduced first, so the
    # interval [1.0.0, 1.0.0) is empty and nothing is affected.
    empty = [rng("SEMVER", ("fixed", "1.0.0"), ("introduced", "1.0.0"))]
    assert evaluate("npm", "1.0.0", empty, [])[0] is Verdict.NOT_AFFECTED
    # introduced and last_affected at the same version: single point.
    point = [rng("SEMVER", ("last_affected", "1.0.0"), ("introduced", "1.0.0"))]
    assert evaluate("npm", "1.0.0", point, [])[0] is Verdict.AFFECTED


def test_unbounded_last_interval_and_ignored_extra_introduced():
    r = [rng("SEMVER", ("introduced", "1.0.0"), ("introduced", "2.0.0"))]
    assert evaluate("npm", "1.5.0", r, [])[0] is Verdict.AFFECTED
    assert evaluate("npm", "0.9.0", r, [])[0] is Verdict.NOT_AFFECTED


def test_compare():
    assert compare("npm", "1.0.0-alpha", "1.0.0") == -1
    assert compare("PyPI", "1.0.post1", "1.0") == 1


def test_lowest_fixed_outside():
    rules = [AdvisoryRule(ranges=tuple(LODASH))]
    cands = ["4.17.19", "4.17.22", "4.17.21", "bad", "5.0.0"]
    assert lowest_fixed_outside("npm", "4.17.15", cands, rules) == "4.17.21"
    assert lowest_fixed_outside("npm", "5.0.0", cands, rules) is None
    assert lowest_fixed_outside("npm", "bad", cands, rules) is None
