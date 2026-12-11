"""Lockfile upload route (Requirements 1.8, 17, 18.1-18.3).

The body is the raw lockfile (``application/octet-stream``). The size cap is checked on
``Content-Length`` and again while streaming, before any parsing. ``filename`` is display-only
and never touches the file system.
"""

from dataclasses import asdict
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query, Request

from blast_radius.api.deps import get_repo, get_settings
from blast_radius.api.models import SERVICE_NAME, ImportResult
from blast_radius.config import Settings
from blast_radius.db.repo import Repository
from blast_radius.errors import ApiError
from blast_radius.ingest.pipeline import import_lockfile

router = APIRouter()

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
_FORBIDDEN_IN_FILENAME = ("..", "/", "\\", "\x00")


def check_display_filename(name: str | None) -> str | None:
    """Reject traversal fragments in the display name (Property 24). Returns the name unchanged."""
    if name is None:
        return None
    if not name or len(name) > 128 or any(f in name for f in _FORBIDDEN_IN_FILENAME):
        raise ApiError("validation_error", 422, "filename must be a plain file name")
    if any(ord(c) < 32 for c in name):
        raise ApiError("validation_error", 422, "filename must be a plain file name")
    return name


async def read_capped(request: Request, limit: int = MAX_UPLOAD_BYTES) -> bytes:
    declared = request.headers.get("content-length")
    if declared is not None:
        try:
            if int(declared) > limit:
                raise ApiError("file_too_large", 413, f"lockfiles are limited to {limit} bytes")
        except ValueError:
            raise ApiError("validation_error", 422, "invalid Content-Length") from None
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise ApiError("file_too_large", 413, f"lockfiles are limited to {limit} bytes")
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("/services/{name}/lockfile", response_model=ImportResult)
async def upload_lockfile(
    request: Request,
    name: Annotated[str, Path(pattern=SERVICE_NAME)],
    repo: Annotated[Repository, Depends(get_repo)],
    settings: Annotated[Settings, Depends(get_settings)],
    format: Annotated[Literal["npm", "pip", "cargo", "uv", "poetry"], Query()],
    filename: Annotated[str | None, Query(max_length=128)] = None,
    force: bool = False,
) -> ImportResult:
    if settings.read_only:
        raise ApiError("read_only", 403, "The store is open read-only")
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type != "application/octet-stream":
        raise ApiError(
            "unsupported_media_type", 415, "send the lockfile as application/octet-stream"
        )
    display = check_display_filename(filename)
    data = await read_capped(request)
    if not data:
        raise ApiError("validation_error", 422, "the lockfile is empty")
    result = await import_lockfile(repo, name, format, data, file_name=display, force=force)
    body = asdict(result)
    body["unmatched"] = list(body["unmatched"])
    return ImportResult(**body)
