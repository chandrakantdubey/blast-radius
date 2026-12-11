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
