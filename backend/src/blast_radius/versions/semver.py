"""SemVer 2.0.0 parsing and precedence comparison (npm, crates.io)."""

import re
from dataclasses import dataclass

from blast_radius.versions.errors import VersionParseError

# Official regex from https://semver.org
_SEMVER_RE = re.compile(
    r"^(?P<major>0|[1-9]\d*)\.(?P<minor>0|[1-9]\d*)\.(?P<patch>0|[1-9]\d*)"
    r"(?:-(?P<pre>(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)"
    r"(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?"
    r"(?:\+(?P<build>[0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*))?$"
)


@dataclass(frozen=True)
class SemVer:
    major: int
    minor: int
    patch: int
    prerelease: tuple[str, ...] = ()
    build: tuple[str, ...] = ()


def parse(text: str) -> SemVer:
    """Parse a SemVer 2.0.0 string. Raises VersionParseError when invalid."""
    # `$` matches before a trailing newline, so reject it explicitly.
    match = _SEMVER_RE.match(text) if text.isascii() and "\n" not in text else None
    if match is None:
        raise VersionParseError(f"not a valid semver version: {text!r}")
    pre = match["pre"]
    build = match["build"]
    return SemVer(
        int(match["major"]),
        int(match["minor"]),
        int(match["patch"]),
        tuple(pre.split(".")) if pre else (),
        tuple(build.split(".")) if build else (),
    )


def _cmp_identifier(a: str, b: str) -> int:
    a_num, b_num = a.isdigit(), b.isdigit()
    if a_num and b_num:
        return (int(a) > int(b)) - (int(a) < int(b))
    if a_num != b_num:
        return -1 if a_num else 1  # numeric identifiers are lower
    return (a > b) - (a < b)  # ASCII order


def compare_parsed(a: SemVer, b: SemVer) -> int:
    """Return -1, 0, or 1 by SemVer precedence. Build metadata is ignored."""
    for x, y in ((a.major, b.major), (a.minor, b.minor), (a.patch, b.patch)):
        if x != y:
            return -1 if x < y else 1
    if not a.prerelease or not b.prerelease:
        if a.prerelease == b.prerelease:
            return 0
        return 1 if not a.prerelease else -1  # release is greater than prerelease
    for x, y in zip(a.prerelease, b.prerelease, strict=False):
        c = _cmp_identifier(x, y)
        if c:
            return c
    return (len(a.prerelease) > len(b.prerelease)) - (len(a.prerelease) < len(b.prerelease))


def compare(a: str, b: str) -> int:
    """Compare two version strings. Raises VersionParseError if either is invalid."""
    return compare_parsed(parse(a), parse(b))
