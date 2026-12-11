"""OSV range evaluation: interval algorithm over ecosystem-specific version order."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import Enum
from functools import cmp_to_key
from typing import Any, Literal

from blast_radius.versions import pep440, semver
from blast_radius.versions.errors import VersionParseError

Ecosystem = Literal["npm", "PyPI", "crates.io"]
EventKind = Literal["introduced", "fixed", "last_affected"]

# At equal versions: introduced, then last_affected, then fixed.
_KIND_RANK: dict[str, int] = {"introduced": 0, "last_affected": 1, "fixed": 2}


@dataclass(frozen=True)
class Event:
    kind: EventKind
    version: str


@dataclass(frozen=True)
class OsvRange:
    type: Literal["SEMVER", "ECOSYSTEM"]
    events: tuple[Event, ...]


@dataclass(frozen=True)
class AdvisoryRule:
    """The affected-version data one advisory holds for one package."""

    ranges: tuple[OsvRange, ...] = ()
    versions: tuple[str, ...] = ()


class Verdict(Enum):
    AFFECTED = "AFFECTED"
    NOT_AFFECTED = "NOT_AFFECTED"
    UNMATCHED = "UNMATCHED"


def _parser(eco: str) -> Callable[[str], Any]:
    if eco in ("npm", "crates.io"):
        return semver.parse
    if eco == "PyPI":
        return pep440.parse
    raise ValueError(f"unsupported ecosystem: {eco!r}")


def _cmp(eco: str) -> Callable[[Any, Any], int]:
    return semver.compare_parsed if eco in ("npm", "crates.io") else pep440.compare_parsed


def parse(eco: Ecosystem, v: str) -> Any:
    """Parse a version for the ecosystem. Raises VersionParseError."""
    return _parser(eco)(v)


def compare(eco: Ecosystem, a: str, b: str) -> int:
    """Return -1, 0, or 1. Raises VersionParseError on unparseable input."""
    return _cmp(eco)(parse(eco, a), parse(eco, b))


# An interval is (start, end, end_inclusive); start None means "lowest possible"
# (introduced "0"), end None means unbounded above.
_Interval = tuple[Any, Any, bool]


def _intervals(eco: str, rng: OsvRange) -> list[_Interval]:
    """Build intervals for one range. Raises VersionParseError on a bad boundary."""
    parse_one = _parser(eco)
    cmp = _cmp(eco)
    parsed: list[tuple[str, Any]] = []  # (kind, parsed version or None for "0")
    for ev in rng.events:
        if ev.kind == "introduced" and ev.version == "0":
            parsed.append((ev.kind, None))
        else:
            parsed.append((ev.kind, parse_one(ev.version)))

    def event_cmp(x: tuple[str, Any], y: tuple[str, Any]) -> int:
        if x[1] is None or y[1] is None:
            c = (x[1] is not None) - (y[1] is not None)
        else:
            c = cmp(x[1], y[1])
        return c or _KIND_RANK[x[0]] - _KIND_RANK[y[0]]

    parsed.sort(key=cmp_to_key(event_cmp))
    out: list[_Interval] = []
    open_: tuple[bool, Any] | None = None
    for kind, ver in parsed:
        if kind == "introduced":
            if open_ is None:
                open_ = (True, ver)
        elif open_ is not None:
            out.append((open_[1], ver, kind == "last_affected"))
            open_ = None
    if open_ is not None:
        out.append((open_[1], None, False))
    return out


def _in_interval(cmp: Callable[[Any, Any], int], v: Any, iv: _Interval) -> bool:
    start, end, inclusive = iv
    if start is not None and cmp(v, start) < 0:
        return False
    if end is None:
        return True
    c = cmp(v, end)
    return c <= 0 if inclusive else c < 0


def evaluate(
    eco: Ecosystem,
    version: str,
    ranges: Sequence[OsvRange],
    versions: Sequence[str],
) -> tuple[Verdict, str | None]:
    """Decide whether `version` is affected.

    Returns (verdict, reason). UNMATCHED carries the unparseable-version reason.
    When a range with an unparseable boundary is skipped and the version is not
    otherwise affected, the verdict is NOT_AFFECTED and the reason names the
    skipped range. A skipped range never yields AFFECTED.
    """
    parse_one = _parser(eco)
    cmp = _cmp(eco)
    try:
        v = parse_one(version)
    except VersionParseError:
        return Verdict.UNMATCHED, f'unparseable version "{version}" for {eco}'

    for listed in versions:
        try:
            if cmp(v, parse_one(listed)) == 0:
                return Verdict.AFFECTED, None
        except VersionParseError:
            continue

    skipped: list[str] = []
    for rng in ranges:
        try:
            intervals = _intervals(eco, rng)
        except VersionParseError as exc:
            skipped.append(f"skipped range with unparseable boundary: {exc}")
            continue
        if any(_in_interval(cmp, v, iv) for iv in intervals):
            return Verdict.AFFECTED, None
    return Verdict.NOT_AFFECTED, "; ".join(skipped) or None


def lowest_fixed_outside(
    eco: Ecosystem,
    current: str,
    candidates: Iterable[str],
    rules: Iterable[AdvisoryRule],
) -> str | None:
    """Return the lowest candidate above `current` that no rule affects."""
    parse_one = _parser(eco)
    cmp = _cmp(eco)
    rule_list = list(rules)
    try:
        cur = parse_one(current)
    except VersionParseError:
        return None
    best: tuple[Any, str] | None = None
    for cand in candidates:
        try:
            p = parse_one(cand)
        except VersionParseError:
            continue
        if cmp(p, cur) <= 0:
            continue
        if best is not None and cmp(p, best[0]) >= 0:
            continue
        if all(
            evaluate(eco, cand, r.ranges, r.versions)[0] is Verdict.NOT_AFFECTED for r in rule_list
        ):
            best = (p, cand)
    return best[1] if best else None
