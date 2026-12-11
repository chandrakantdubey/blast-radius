"""Typed errors shared by the database worker, repository, and API layers."""

from typing import Any


class ApiError(Exception):
    """An error that maps directly to an HTTP error envelope."""

    def __init__(
        self,
        code: str,
        status: int,
        message: str,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.message = message
        self.details = details or []


class RepositoryError(Exception):
    """Base class for errors raised by the database worker and repository."""


class QueryTimeout(RepositoryError):
    """A statement exceeded the connection's statement_timeout."""


class StoreLocked(RepositoryError):
    """Another process owns the store file."""


class ReadOnlyViolation(RepositoryError):
    """A write was attempted on a read-only connection."""


class Conflict(RepositoryError):
    """A uniqueness constraint was violated."""


class StoreUnavailable(RepositoryError):
    """Any other store failure (closed worker, unexpected operational error)."""
