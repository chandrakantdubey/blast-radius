"""Lockfile import: hash, parse (pure, before any transaction), then one write job."""

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from blast_radius.db.repo import Repository
from blast_radius.errors import ApiError
from blast_radius.ingest.models import AdvisoryMeta, ImportMeta, ImportResult, ParsedLockfile
from blast_radius.ingest.npm_lock import parse_package_lock
from blast_radius.ingest.osv import OsvSkipped, OsvValidationError, validate_osv_bytes
from blast_radius.ingest.pip_requirements import parse_requirements
from blast_radius.ingest.toml_locks import parse_cargo_lock, parse_poetry_lock, parse_uv_lock

SERVICE_NAME = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
DEFAULT_FILE_NAMES = {
    "npm": "package-lock.json",
    "pip": "requirements.txt",
    "cargo": "Cargo.lock",
    "uv": "uv.lock",
    "poetry": "poetry.lock",
}
_PARSERS: dict[str, Callable[[bytes, str], ParsedLockfile]] = {
    "npm": parse_package_lock,
    "pip": parse_requirements,
    "cargo": parse_cargo_lock,
    "uv": parse_uv_lock,
    "poetry": parse_poetry_lock,
}
# Seed manifest format -> import format
MANIFEST_FORMATS = {
    "npm-lock": "npm",
    "pip": "pip",
    "requirements": "pip",
    "cargo-lock": "cargo",
    "uv-lock": "uv",
    "poetry-lock": "poetry",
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


MAX_OSV_FILE_BYTES = 5 * 1024 * 1024
_NON_ADVISORY_FILES = {"manifest.json"}


@dataclass
class AdvisoryImportReport:
    """Result of importing a directory: what was stored, what was skipped, what did not match."""

    imported: list[str] = field(default_factory=list)
    skipped: list[dict[str, str]] = field(default_factory=list)  # {file, field, reason}
    unmatched: list[dict[str, str]] = field(default_factory=list)
    affected_versions: int = 0
    git_ranges_ignored: int = 0


async def import_advisories(
    repo: Repository, directory: str | Path, *, imported_at: str | None = None
) -> AdvisoryImportReport:
    """Import every OSV ``*.json`` under ``directory``; a bad file is reported and skipped.

    Each file is its own transaction, so one failure never undoes the others (Requirement 4.7).
    """
    root = Path(directory)
    stamp = imported_at or _now()
    report = AdvisoryImportReport()
    files = sorted(
        p for p in root.rglob("*.json") if p.is_file() and p.name not in _NON_ADVISORY_FILES
    )
    for path in files:
        name = path.relative_to(root).as_posix()
        try:
            if path.stat().st_size > MAX_OSV_FILE_BYTES:
                raise OsvValidationError(name, "$", "file larger than 5 MiB")
            data = path.read_bytes()
            adv = validate_osv_bytes(data, name)
        except OsvSkipped as exc:
            report.skipped.append({"file": name, "field": "affected", "reason": exc.reason})
            continue
        except OsvValidationError as exc:
            report.skipped.append(exc.as_report())
            continue
        except OSError as exc:
            report.skipped.append({"file": name, "field": "$", "reason": f"unreadable: {exc}"})
            continue
        meta = AdvisoryMeta(
            file_name=name, sha256=hashlib.sha256(data).hexdigest(), imported_at=stamp
        )
        result = await repo.import_advisory(adv, meta)
        report.imported.append(result.id)
        report.affected_versions += result.matched
        report.git_ranges_ignored += result.git_ranges_ignored
        report.unmatched.extend(result.unmatched)
    return report


@dataclass
class ReseedReport:
    """What a reseed imported."""

    advisories: AdvisoryImportReport
    services: list[str] = field(default_factory=list)


async def import_seeds(
    repo: Repository, seeds_dir: str | Path, *, imported_at: str | None = None
) -> list[str]:
    """Import every project in ``seeds_dir/manifest.json``, sorted by project then file.

    The Service name is the manifest entry's ``service`` when present (a project with two
    lockfiles), otherwise its ``project``. ``imported_at`` defaults to the manifest clock.
    """
    root = Path(seeds_dir)
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    stamp = imported_at or manifest["imported_at"]
    entries = sorted(manifest["projects"], key=lambda e: (e["project"], e["file"]))
    names: list[str] = []
    for entry in entries:
        fmt = MANIFEST_FORMATS[entry["format"]]
        name = entry.get("service", entry["project"])
        sub = entry.get("dir", "")
        data = (root / entry["project"] / sub / entry["file"]).read_bytes()
        await import_lockfile(repo, name, fmt, data, file_name=entry["file"], imported_at=stamp)
        names.append(name)
    return names


async def reseed(repo: Repository, data_dir: str | Path) -> ReseedReport:
    """Import committed advisories, then seed lockfiles, with the manifest's fixed clock."""
    root = Path(data_dir)
    manifest = json.loads((root / "seeds" / "manifest.json").read_text(encoding="utf-8"))
    stamp = manifest["imported_at"]
    advisories = await import_advisories(repo, root / "osv", imported_at=stamp)
    services = await import_seeds(repo, root / "seeds", imported_at=stamp)
    return ReseedReport(advisories=advisories, services=services)
