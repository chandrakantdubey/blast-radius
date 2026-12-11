"""OSV record validation. Pure: a decoded record (or bytes) in, a model out."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import cmp_to_key
from typing import Any

from blast_radius.versions.errors import VersionParseError
from blast_radius.versions.ranges import Ecosystem, Event, OsvRange, compare

SUPPORTED_ECOSYSTEMS: tuple[str, ...] = ("npm", "PyPI", "crates.io")
SEVERITIES = ("CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN")
_SEVERITY_ALIASES = {"MODERATE": "MEDIUM"}
_EVENT_KINDS = ("introduced", "fixed", "last_affected")
_SUMMARY_FALLBACK_CHARS = 200


class OsvValidationError(Exception):
    """A record is malformed. Reported as `{file, field, reason}`."""

    def __init__(self, file_name: str, field_name: str, reason: str) -> None:
        super().__init__(f"{file_name}: {field_name}: {reason}")
        self.file_name = file_name
        self.field = field_name
        self.reason = reason

    def as_report(self) -> dict[str, str]:
        return {"file": self.file_name, "field": self.field, "reason": self.reason}


class OsvSkipped(Exception):
    """A well-formed record that holds nothing we import (not an error)."""

    def __init__(self, file_name: str, reason: str) -> None:
        super().__init__(f"{file_name}: {reason}")
        self.file_name = file_name
        self.reason = reason


@dataclass(frozen=True)
class OsvAffectedPackage:
    """Merged affected-version data for one package of one advisory."""

    ecosystem: Ecosystem
    name: str
    ranges: tuple[OsvRange, ...] = ()
    versions: tuple[str, ...] = ()
    fixed: tuple[str, ...] = ()


@dataclass(frozen=True)
class OsvAdvisory:
    id: str
    summary: str
    severity: str
    published: str
    modified: str
    aliases: tuple[str, ...]
    affected: tuple[OsvAffectedPackage, ...]
    git_ranges_ignored: int = 0
    skipped: tuple[str, ...] = field(default=())  # reasons for unsupported entries


def _str_list(file_name: str, path: str, value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
        raise OsvValidationError(file_name, path, "must be a list of strings")
    return value


def _severity(record: dict[str, Any]) -> str:
    db = record.get("database_specific")
    raw = db.get("severity") if isinstance(db, dict) else None
    if not isinstance(raw, str):
        return "UNKNOWN"
    up = raw.strip().upper()
    up = _SEVERITY_ALIASES.get(up, up)
    return up if up in SEVERITIES else "UNKNOWN"


def _summary(record: dict[str, Any]) -> str:
    summary = record.get("summary")
    if isinstance(summary, str) and summary.strip():
        return summary
    details = record.get("details")
    if isinstance(details, str):
        return details[:_SUMMARY_FALLBACK_CHARS]
    return ""


def _sort_versions(eco: Ecosystem, values: set[str]) -> tuple[str, ...]:
    """Order by the ecosystem's version order; unparseable values go last, by text."""
    good: list[str] = []
    bad: list[str] = []
    for v in sorted(values):
        try:
            compare(eco, v, v)
            good.append(v)
        except VersionParseError:
            bad.append(v)
    good.sort(key=cmp_to_key(lambda a, b: compare(eco, a, b)))
    return (*good, *bad)


def _parse_ranges(
    file_name: str, path: str, entry: dict[str, Any]
) -> tuple[list[OsvRange], set[str], int]:
    """Return (ranges, fixed values, count of ignored GIT ranges)."""
    raw = entry.get("ranges")
    if raw is None:
        return [], set(), 0
    if not isinstance(raw, list):
        raise OsvValidationError(file_name, path, "must be a list")
    ranges: list[OsvRange] = []
    fixed: set[str] = set()
    git = 0
    for i, rng in enumerate(raw):
        here = f"{path}[{i}]"
        if not isinstance(rng, dict):
            raise OsvValidationError(file_name, here, "must be an object")
        rtype = rng.get("type")
        if rtype == "GIT":
            git += 1
            continue
        if rtype not in ("SEMVER", "ECOSYSTEM"):
            raise OsvValidationError(file_name, f"{here}.type", "must be SEMVER, ECOSYSTEM, or GIT")
        events_raw = rng.get("events")
        if not isinstance(events_raw, list):
            raise OsvValidationError(file_name, f"{here}.events", "must be a list")
        events: list[Event] = []
        for j, ev in enumerate(events_raw):
            if not isinstance(ev, dict):
                raise OsvValidationError(file_name, f"{here}.events[{j}]", "must be an object")
            pairs = [(k, v) for k, v in ev.items() if k in _EVENT_KINDS]
            if len(pairs) != 1 or not isinstance(pairs[0][1], str):
                if not pairs and "limit" in ev:
                    continue
                raise OsvValidationError(
                    file_name,
                    f"{here}.events[{j}]",
                    "must hold one of introduced, fixed, last_affected as a string",
                )
            kind, version = pairs[0]
            events.append(Event(kind=kind, version=version))  # type: ignore[arg-type]
            if kind == "fixed":
                fixed.add(version)
        ranges.append(OsvRange(type=rtype, events=tuple(events)))
    return ranges, fixed, git


def validate_osv(record: Any, file_name: str = "<memory>") -> OsvAdvisory:
    """Validate a decoded OSV record.

    Raises OsvValidationError on the first failing field and OsvSkipped when no
    `affected` entry uses a supported ecosystem.
    """
    if not isinstance(record, dict):
        raise OsvValidationError(file_name, "$", "record must be a JSON object")
    for name in ("id", "modified"):
        value = record.get(name)
        if not isinstance(value, str) or not value:
            raise OsvValidationError(file_name, name, "required non-empty string")
    affected = record.get("affected")
    if not isinstance(affected, list) or not affected:
        raise OsvValidationError(file_name, "affected", "required non-empty list")

    by_pkg: dict[tuple[str, str], dict[str, Any]] = {}
    skipped: list[str] = []
    git_total = 0
    for i, entry in enumerate(affected):
        here = f"affected[{i}]"
        if not isinstance(entry, dict):
            raise OsvValidationError(file_name, here, "must be an object")
        pkg = entry.get("package")
        if not isinstance(pkg, dict):
            raise OsvValidationError(file_name, f"{here}.package", "required object")
        eco = pkg.get("ecosystem")
        pname = pkg.get("name")
        if not isinstance(eco, str) or not eco:
            raise OsvValidationError(file_name, f"{here}.package.ecosystem", "required string")
        if not isinstance(pname, str) or not pname:
            raise OsvValidationError(file_name, f"{here}.package.name", "required string")
        ranges, fixed, git = _parse_ranges(file_name, f"{here}.ranges", entry)
        versions = _str_list(file_name, f"{here}.versions", entry.get("versions"))
        git_total += git
        if eco not in SUPPORTED_ECOSYSTEMS:
            skipped.append(f"unsupported ecosystem {eco!r} for package {pname!r}")
            continue
        slot = by_pkg.setdefault((eco, pname), {"ranges": [], "versions": set(), "fixed": set()})
        for r in ranges:
            if r not in slot["ranges"]:
                slot["ranges"].append(r)
        slot["versions"].update(versions)
        slot["fixed"].update(fixed)

    if not by_pkg:
        raise OsvSkipped(file_name, skipped[0] if skipped else "no supported affected package")

    packages = tuple(
        OsvAffectedPackage(
            ecosystem=eco,  # type: ignore[arg-type]
            name=name,
            ranges=tuple(slot["ranges"]),
            versions=_sort_versions(eco, slot["versions"]),  # type: ignore[arg-type]
            fixed=_sort_versions(eco, slot["fixed"]),  # type: ignore[arg-type]
        )
        for (eco, name), slot in sorted(by_pkg.items())
    )
    published = record.get("published")
    return OsvAdvisory(
        id=record["id"],
        summary=_summary(record),
        severity=_severity(record),
        published=published if isinstance(published, str) else "",
        modified=record["modified"],
        aliases=tuple(_str_list(file_name, "aliases", record.get("aliases"))),
        affected=packages,
        git_ranges_ignored=git_total,
        skipped=tuple(skipped),
    )


def validate_osv_bytes(data: bytes, file_name: str) -> OsvAdvisory:
    """Decode JSON bytes and validate. Bad JSON becomes an OsvValidationError."""
    try:
        record = json.loads(data)
    except (ValueError, RecursionError) as exc:
        raise OsvValidationError(file_name, "$", f"invalid JSON: {exc}") from exc
    return validate_osv(record, file_name)
