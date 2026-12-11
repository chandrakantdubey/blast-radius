"""Evaluator case table (Requirement 19.6).

Expected verdicts come from the specifications, not from running the code:
semver.org 2.0.0 sections 2, 9, 10, 11 (precedence; build metadata ignored;
prerelease below release; numeric identifiers compared numerically and below
alphanumeric ones; a longer prerelease list wins on an equal prefix), PEP 440
(epochs, normalization, and the ordering chain
dev < a < b < rc < final < post, local versions after the public version), and
the OSV schema (`introduced` inclusive, `fixed` exclusive, `last_affected`
inclusive, `introduced: "0"` lowest, an open last interval unbounded).
"""

import pytest

from blast_radius.versions.ranges import Event, OsvRange, Verdict, evaluate

A, N, U = Verdict.AFFECTED, Verdict.NOT_AFFECTED, Verdict.UNMATCHED


def rng(kind: str, *events: tuple[str, str]) -> OsvRange:
    return OsvRange(kind, tuple(Event(k, v) for k, v in events))  # type: ignore[arg-type]


def sem(*events: tuple[str, str]) -> list[OsvRange]:
    return [rng("SEMVER", *events)]


def eco(*events: tuple[str, str]) -> list[OsvRange]:
    return [rng("ECOSYSTEM", *events)]


I, F, L = "introduced", "fixed", "last_affected"  # noqa: E741

# (id, version, ranges, explicit versions, expected)
NPM_CASES = [
    # introduced 0, fixed 1.2.3 (lodash-style shape).
    ("below-fixed", "1.2.2", sem((I, "0"), (F, "1.2.3")), (), A),
    ("fixed-equals-version", "1.2.3", sem((I, "0"), (F, "1.2.3")), (), N),
    ("above-fixed", "1.2.4", sem((I, "0"), (F, "1.2.3")), (), N),
    ("introduced-zero-lowest", "0.0.0", sem((I, "0"), (F, "1.2.3")), (), A),
    ("prerelease-below-fixed-release", "1.2.3-rc.1", sem((I, "0"), (F, "1.2.3")), (), A),
    ("build-ignored-equals-fixed", "1.2.3+build.5", sem((I, "0"), (F, "1.2.3")), (), N),
    ("build-ignored-below-fixed", "1.2.2+build", sem((I, "0"), (F, "1.2.3")), (), A),
    ("numeric-not-lexical-below", "1.9.0", sem((I, "0"), (F, "1.10.0")), (), A),
    ("numeric-not-lexical-fixed", "1.10.0", sem((I, "0"), (F, "1.10.0")), (), N),
    # introduced 1.0.0, fixed 2.0.0.
    ("below-introduced", "0.9.9", sem((I, "1.0.0"), (F, "2.0.0")), (), N),
    ("introduced-equals-version", "1.0.0", sem((I, "1.0.0"), (F, "2.0.0")), (), A),
    ("prerelease-below-introduced", "1.0.0-rc.1", sem((I, "1.0.0"), (F, "2.0.0")), (), N),
    ("inside-interval", "1.9.9", sem((I, "1.0.0"), (F, "2.0.0")), (), A),
    ("fixed-equals-version-2", "2.0.0", sem((I, "1.0.0"), (F, "2.0.0")), (), N),
    ("prerelease-of-fixed-affected", "2.0.0-alpha", sem((I, "1.0.0"), (F, "2.0.0")), (), A),
    ("build-on-introduced", "1.0.0+meta", sem((I, "1.0.0"), (F, "2.0.0")), (), A),
    # last_affected inclusive.
    ("last-affected-equals-version", "3.1.0", sem((I, "0"), (L, "3.1.0")), (), A),
    ("above-last-affected", "3.1.1", sem((I, "0"), (L, "3.1.0")), (), N),
    ("prerelease-of-last-affected", "3.1.0-beta", sem((I, "0"), (L, "3.1.0")), (), A),
    ("build-of-last-affected", "3.1.0+x", sem((I, "0"), (L, "3.1.0")), (), A),
    ("below-last-affected", "3.0.99", sem((I, "0"), (L, "3.1.0")), (), A),
    # semver.org section 11 prerelease precedence.
    (
        "shorter-prerelease-below-introduced",
        "1.0.0-alpha",
        sem((I, "1.0.0-alpha.1"), (F, "1.0.0-beta")),
        (),
        N,
    ),
    (
        "longer-prerelease-at-introduced",
        "1.0.0-alpha.1",
        sem((I, "1.0.0-alpha.1"), (F, "1.0.0-beta")),
        (),
        A,
    ),
    (
        "alphanumeric-above-numeric",
        "1.0.0-alpha.beta",
        sem((I, "1.0.0-alpha.1"), (F, "1.0.0-beta")),
        (),
        A,
    ),
    ("prerelease-fixed-equals", "1.0.0-beta", sem((I, "1.0.0-alpha.1"), (F, "1.0.0-beta")), (), N),
    (
        "release-above-prerelease-fixed",
        "1.0.0",
        sem((I, "1.0.0-alpha.1"), (F, "1.0.0-beta")),
        (),
        N,
    ),
    (
        "numeric-identifier-11-above-2",
        "1.0.0-beta.11",
        sem((I, "1.0.0-beta.2"), (F, "1.0.0-rc.1")),
        (),
        A,
    ),
    (
        "prerelease-at-introduced",
        "1.0.0-beta.2",
        sem((I, "1.0.0-beta.2"), (F, "1.0.0-rc.1")),
        (),
        A,
    ),
    (
        "prerelease-below-introduced-2",
        "1.0.0-beta",
        sem((I, "1.0.0-beta.2"), (F, "1.0.0-rc.1")),
        (),
        N,
    ),
    ("rc-fixed-equals", "1.0.0-rc.1", sem((I, "1.0.0-beta.2"), (F, "1.0.0-rc.1")), (), N),
    # Several ranges, unbounded interval, event order, empty interval.
    (
        "two-ranges-first",
        "1.4.9",
        sem((I, "1.0.0"), (F, "1.5.0"), (I, "2.0.0"), (F, "2.3.0")),
        (),
        A,
    ),
    ("two-ranges-gap", "1.9.0", sem((I, "1.0.0"), (F, "1.5.0"), (I, "2.0.0"), (F, "2.3.0")), (), N),
    (
        "two-ranges-second-start",
        "2.0.0",
        sem((I, "1.0.0"), (F, "1.5.0"), (I, "2.0.0"), (F, "2.3.0")),
        (),
        A,
    ),
    (
        "two-ranges-second-fixed",
        "2.3.0",
        sem((I, "1.0.0"), (F, "1.5.0"), (I, "2.0.0"), (F, "2.3.0")),
        (),
        N,
    ),
    ("unbounded-high", "99.0.0", sem((I, "5.0.0")), (), A),
    ("unbounded-below-introduced", "4.9.9", sem((I, "5.0.0")), (), N),
    ("events-listed-out-of-order", "1.5.0", sem((F, "2.0.0"), (I, "1.0.0")), (), A),
    ("introduced-equals-fixed-empty", "1.0.0", sem((I, "1.0.0"), (F, "1.0.0")), (), N),
    ("introduced-equals-last-affected", "1.0.0", sem((I, "1.0.0"), (L, "1.0.0")), (), A),
    # Explicit versions list compared by parsed value.
    ("versions-list-hit", "2.0.0", [], ("1.0.0", "2.0.0"), A),
    ("versions-list-build-equal", "2.0.0+x", [], ("1.0.0", "2.0.0"), A),
    ("versions-list-miss", "1.5.0", [], ("1.0.0", "2.0.0"), N),
    # Unparseable under strict semver (semver.org section 2 grammar).
    ("unparseable-word", "not-a-version", sem((I, "0"), (F, "1.0.0")), (), U),
    ("unparseable-two-part", "1.2", sem((I, "0"), (F, "1.0.0")), (), U),
    ("unparseable-leading-zero", "01.2.3", sem((I, "0"), (F, "1.0.0")), (), U),
    ("unparseable-v-prefix", "v1.2.3", sem((I, "0"), (F, "9.0.0")), (), U),
    ("unparseable-empty", "", sem((I, "0"), (F, "1.0.0")), (), U),
    ("unparseable-boundary-skipped", "0.5.0", sem((I, "0"), (F, "garbage")), (), N),
]

PYPI_CASES = [
    # introduced 0, fixed 1.0.
    ("below-fixed", "0.9", eco((I, "0"), (F, "1.0")), (), A),
    ("fixed-equals-version", "1.0", eco((I, "0"), (F, "1.0")), (), N),
    ("trailing-zero-equal", "1.0.0", eco((I, "0"), (F, "1.0")), (), N),
    ("dev-below-release", "1.0.dev1", eco((I, "0"), (F, "1.0")), (), A),
    ("rc-below-release", "1.0rc1", eco((I, "0"), (F, "1.0")), (), A),
    ("post-above-release", "1.0.post1", eco((I, "0"), (F, "1.0")), (), N),
    ("local-above-public", "1.0+local", eco((I, "0"), (F, "1.0")), (), N),
    ("post-of-lower-release", "0.9.post1", eco((I, "0"), (F, "1.0")), (), A),
    ("introduced-zero-lowest", "0.0.1", eco((I, "0"), (F, "1.0")), (), A),
    ("numeric-not-lexical-below", "1.9", eco((I, "0"), (F, "1.10")), (), A),
    ("numeric-not-lexical-fixed", "1.10", eco((I, "0"), (F, "1.10")), (), N),
    # Normalization (PEP 440 section "Normalization").
    ("rc-spelling-C", "1.0C1", eco((I, "0"), (F, "1.0rc1")), (), N),
    ("alpha-spelling-equal-last-affected", "1.0a1", eco((I, "0"), (L, "1.0alpha1")), (), A),
    ("post-spelling-implicit", "1.0-1", eco((I, "0"), (F, "1.0.post1")), (), N),
    ("v-prefix-accepted", "v1.0", eco((I, "0"), (F, "1.0")), (), N),
    # PEP 440 ordering chain: b1.dev456 < b2 < b2.post345.dev456 < b2.post345 < rc1.dev456 < rc1.
    ("pre-dev-below-introduced", "1.0b1.dev456", eco((I, "1.0b2"), (F, "1.0rc1")), (), N),
    ("introduced-equals-version", "1.0b2", eco((I, "1.0b2"), (F, "1.0rc1")), (), A),
    ("post-dev-above-introduced", "1.0b2.post345.dev456", eco((I, "1.0b2"), (F, "1.0rc1")), (), A),
    ("post-above-introduced", "1.0b2.post345", eco((I, "1.0b2"), (F, "1.0rc1")), (), A),
    ("rc-dev-below-fixed", "1.0rc1.dev456", eco((I, "1.0b2"), (F, "1.0rc1")), (), A),
    ("rc-fixed-equals", "1.0rc1", eco((I, "1.0b2"), (F, "1.0rc1")), (), N),
    ("beta-below-introduced", "1.0b1", eco((I, "1.0b2"), (F, "1.0rc1")), (), N),
    # Epochs.
    ("epoch-above-fixed-without-epoch", "1!0.5", eco((I, "0"), (F, "2.0")), (), N),
    ("epoch-inside-epoch-range", "1!1.5", eco((I, "1!1.0"), (F, "1!2.0")), (), A),
    ("epoch-zero-below-epoch-range", "2.5", eco((I, "1!1.0"), (F, "1!2.0")), (), N),
    ("epoch-fixed-equals", "1!2.0", eco((I, "1!1.0"), (F, "1!2.0")), (), N),
    ("epoch-introduced-equals", "1!1.0", eco((I, "1!1.0"), (F, "1!2.0")), (), A),
    ("epoch-below-introduced", "1!0.9", eco((I, "1!1.0"), (F, "1!2.0")), (), N),
    ("epoch-zero-below-epoch-fixed", "99.0", eco((I, "0"), (F, "1!0")), (), A),
    # last_affected inclusive.
    ("last-affected-equals-version", "2.0.1", eco((I, "0"), (L, "2.0.1")), (), A),
    ("post-above-last-affected", "2.0.1.post1", eco((I, "0"), (L, "2.0.1")), (), N),
    ("above-last-affected", "2.0.2", eco((I, "0"), (L, "2.0.1")), (), N),
    ("rc-of-last-affected", "2.0.1rc1", eco((I, "0"), (L, "2.0.1")), (), A),
    ("local-above-last-affected", "2.0.1+local", eco((I, "0"), (L, "2.0.1")), (), N),
    # Django-style two disjoint ranges.
    (
        "django-first-affected",
        "3.2.13",
        eco((I, "3.2"), (F, "3.2.14"), (I, "4.0"), (F, "4.0.6")),
        (),
        A,
    ),
    (
        "django-first-fixed",
        "3.2.14",
        eco((I, "3.2"), (F, "3.2.14"), (I, "4.0"), (F, "4.0.6")),
        (),
        N,
    ),
    ("django-gap", "3.1", eco((I, "3.2"), (F, "3.2.14"), (I, "4.0"), (F, "4.0.6")), (), N),
    (
        "django-second-affected",
        "4.0.5",
        eco((I, "3.2"), (F, "3.2.14"), (I, "4.0"), (F, "4.0.6")),
        (),
        A,
    ),
    (
        "django-second-fixed",
        "4.0.6",
        eco((I, "3.2"), (F, "3.2.14"), (I, "4.0"), (F, "4.0.6")),
        (),
        N,
    ),
    # Unbounded, empty interval, event order.
    ("unbounded-high", "100.0", eco((I, "3.0")), (), A),
    ("unbounded-dev-below-introduced", "3.0.dev1", eco((I, "3.0")), (), N),
    ("unbounded-below-introduced", "2.9", eco((I, "3.0")), (), N),
    ("events-listed-out-of-order", "1.5", eco((F, "2.0"), (I, "1.0")), (), A),
    ("introduced-equals-fixed-empty", "1.0", eco((I, "1.0"), (F, "1.0")), (), N),
    # Explicit versions list.
    ("versions-list-hit-trailing-zero", "2.0.0", [], ("1.0", "2.0"), A),
    ("versions-list-miss", "2.1", [], ("1.0", "2.0"), N),
    # Unparseable under PEP 440.
    ("unparseable-word", "not-a-version", eco((I, "0"), (F, "1.0")), (), U),
    ("unparseable-x-segment", "1.0.x", eco((I, "0"), (F, "1.0")), (), U),
    ("unparseable-empty", "", eco((I, "0"), (F, "1.0")), (), U),
    ("unparseable-trailing-plus", "1.0+", eco((I, "0"), (F, "1.0")), (), U),
    ("unparseable-double-dot", "1..0", eco((I, "0"), (F, "1.0")), (), U),
    ("unparseable-boundary-skipped", "0.5", eco((I, "0"), (F, "garbage")), (), N),
]


def _params(cases: list) -> list:
    return [pytest.param(v, r, vs, e, id=cid) for cid, v, r, vs, e in cases]


def test_table_has_required_size() -> None:
    assert len(NPM_CASES) >= 30
    assert len(PYPI_CASES) >= 30


@pytest.mark.parametrize(("version", "ranges", "versions", "expected"), _params(NPM_CASES))
def test_npm_cases(
    version: str, ranges: list[OsvRange], versions: tuple[str, ...], expected: Verdict
) -> None:
    assert evaluate("npm", version, ranges, versions)[0] is expected


@pytest.mark.parametrize(("version", "ranges", "versions", "expected"), _params(PYPI_CASES))
def test_pypi_cases(
    version: str, ranges: list[OsvRange], versions: tuple[str, ...], expected: Verdict
) -> None:
    assert evaluate("PyPI", version, ranges, versions)[0] is expected


@pytest.mark.parametrize("ecosystem", ["npm", "PyPI"])
def test_unmatched_and_skipped_carry_a_reason(ecosystem: str) -> None:
    verdict, reason = evaluate(ecosystem, "not-a-version", [], ())  # type: ignore[arg-type]
    assert verdict is U
    assert reason and "not-a-version" in reason
    bad = [rng("ECOSYSTEM", (I, "0"), (F, "garbage"))]
    verdict, reason = evaluate(ecosystem, "0.5.0", bad, ())  # type: ignore[arg-type]
    assert verdict is N
    assert reason and "skipped range" in reason
