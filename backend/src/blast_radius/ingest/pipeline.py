"""Lockfile import: hash, parse (pure, before any transaction), then one write job."""
import hashlib
import re
from collections.abc import Callable
from datetime import UTC, datetime

from blast_radius.db.repo import Repository
from blast_radius.errors import ApiError
from blast_radius.ingest.models import ImportMeta, ImportResult, ParsedLockfile
from blast_radius.ingest.npm_lock import parse_package_lock
from blast_radius.ingest.pip_requirements import parse_requirements

SERVICE_NAME = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
DEFAULT_FILE_NAMES = {"npm": "package-lock.json", "pip": "requirements.txt"}
_PARSERS: dict[str, Callable[[bytes, str], ParsedLockfile]] = {
    "npm": parse_package_lock,
    "pip": parse_requirements,
}


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


async def import_lockfile(
    repo: Repository,
    service: str,
    fmt: str,
    data: bytes,
    *,
    file_name: str | None = None,
    imported_at: str | None = None,
    force: bool = False,
) -> ImportResult:
    """Import one lockfile for ``service``. Raises ``ParseError`` before touching the store."""
    if not SERVICE_NAME.match(service):
        raise ApiError("validation_error", 422, "service name must match [A-Za-z0-9._-]{1,64}")
    parser = _PARSERS.get(fmt)
    if parser is None:
        raise ApiError("validation_error", 422, f"unsupported lockfile format {fmt!r}")
    name = file_name or DEFAULT_FILE_NAMES[fmt]
    sha = hashlib.sha256(data).hexdigest()
    parsed = parser(data, name)
    meta = ImportMeta(
        service=service, file_name=name, sha256=sha, imported_at=imported_at or _now()
    )
    return await repo.import_lockfile(parsed, meta, force)
