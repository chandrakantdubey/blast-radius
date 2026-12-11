"""Typed errors shared by the database worker, repository, and API layers."""

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from blast_radius.ingest.models import ParseError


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


# --- HTTP error envelope and handlers (design: Error Handling) ---

log = logging.getLogger(__name__)


def envelope(
    code: str, message: str, details: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "details": details or []}}


def _respond(status: int, code: str, message: str, details: list[dict[str, Any]] | None = None):
    return JSONResponse(status_code=status, content=envelope(code, message, details))


async def _api_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ApiError)
    return _respond(exc.status, exc.code, exc.message, exc.details)


async def _parse_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ParseError)
    detail = {"file": exc.file_name, "location": exc.location, "reason": exc.reason}
    return _respond(422, "invalid_lockfile", "The lockfile is invalid", [detail])


async def _validation_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    details = [
        {"field": ".".join(str(p) for p in err["loc"]), "message": str(err["msg"])}
        for err in exc.errors()
    ]
    return _respond(422, "validation_error", "The request is invalid", details)


async def _http_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    code = "not_found" if exc.status_code == 404 else "http_error"
    return _respond(exc.status_code, code, str(exc.detail))


async def _query_timeout(_: Request, __: Exception) -> JSONResponse:
    return _respond(503, "query_timeout", "The query timed out; try a lower max_depth")


async def _store_locked(_: Request, __: Exception) -> JSONResponse:
    return _respond(503, "store_locked", "The store is locked by another process")


async def _read_only(_: Request, __: Exception) -> JSONResponse:
    return _respond(403, "read_only", "The store is open read-only")


async def _conflict(_: Request, __: Exception) -> JSONResponse:
    return _respond(409, "conflict", "The write conflicts with existing data")


async def _store_unavailable(_: Request, __: Exception) -> JSONResponse:
    return _respond(503, "store_unavailable", "The store is unavailable")


async def _internal_error(_: Request, exc: Exception) -> JSONResponse:
    log.error("unhandled error: %s", type(exc).__name__, exc_info=exc)
    return _respond(500, "internal_error", "Internal server error")


def install_error_handlers(app: FastAPI) -> None:
    """Register one handler per exception type; bodies never carry traces or paths."""
    app.add_exception_handler(ApiError, _api_error)
    app.add_exception_handler(ParseError, _parse_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(QueryTimeout, _query_timeout)
    app.add_exception_handler(StoreLocked, _store_locked)
    app.add_exception_handler(ReadOnlyViolation, _read_only)
    app.add_exception_handler(Conflict, _conflict)
    app.add_exception_handler(StoreUnavailable, _store_unavailable)
    app.add_exception_handler(Exception, _internal_error)
