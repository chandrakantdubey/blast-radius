"""Pure data models returned by the lockfile parsers."""

from dataclasses import dataclass


class ParseError(Exception):
    """A lockfile is invalid. Carries the file name, the location of the first error, and a reason.

    `location` is a JSON path such as `packages.node_modules/foo.version` or `line 12`.
    """

    def __init__(self, file_name: str, location: str, reason: str) -> None:
        super().__init__(f"{file_name}: {location}: {reason}")
        self.file_name = file_name
        self.location = location
        self.reason = reason


@dataclass(frozen=True)
class ParsedPackage:
    name: str
    version: str


@dataclass(frozen=True)
class ParsedEdge:
    from_name: str
    from_version: str
    to_name: str
    to_version: str


@dataclass(frozen=True)
class DirectRef:
    name: str
    version: str
    dev: bool


@dataclass(frozen=True)
class ParsedLockfile:
    format: str
    ecosystem: str
    packages: tuple[ParsedPackage, ...]
    direct: tuple[DirectRef, ...]
    edges: tuple[ParsedEdge, ...]


@dataclass(frozen=True)
class ImportMeta:
    """Provenance supplied by the caller of an import (Requirement 1.4)."""

    service: str
    file_name: str
    sha256: str
    imported_at: str


@dataclass(frozen=True)
class ImportResult:
    service: str
    sha256: str
    unchanged: bool
    package_versions: int
    package_versions_created: int
    direct_dependencies: int
    advisory_matches: int = 0
    unmatched: tuple[dict[str, str], ...] = ()


@dataclass(frozen=True)
class AdvisoryMeta:
    """Provenance of one OSV file (Requirement 4.2)."""

    file_name: str
    sha256: str
    imported_at: str


@dataclass(frozen=True)
class AdvisoryImportResult:
    """Outcome of one advisory import: matched PackageVersions and unmatched ones with reasons."""

    id: str
    packages: int
    matched: int
    unmatched: tuple[dict[str, str], ...] = ()
    git_ranges_ignored: int = 0
