"""PEP 440 parsing and comparison (PyPI), a thin wrapper over packaging."""
from packaging.version import InvalidVersion, Version

from blast_radius.versions.errors import VersionParseError


def parse(text: str) -> Version:
    """Parse a PEP 440 string. Raises VersionParseError when invalid."""
    try:
        return Version(text)
    except (InvalidVersion, TypeError) as exc:
        raise VersionParseError(f"not a valid PEP 440 version: {text!r}") from exc


def compare_parsed(a: Version, b: Version) -> int:
    return (a > b) - (a < b)


def compare(a: str, b: str) -> int:
    """Compare two version strings. Raises VersionParseError if either is invalid."""
    return compare_parsed(parse(a), parse(b))
