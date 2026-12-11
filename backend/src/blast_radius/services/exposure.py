"""Pure transforms from repository rows to exposure responses (Requirements 7.1 to 7.3, 7.5)."""
from typing import Any

from blast_radius.api.models import (
    AdvisoryExposureResponse,
    AdvisorySummary,
    AffectedVersion,
    ExposurePath,
    PathNode,
    ServiceExposure,
)

SEVERITIES = ("CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN")


def scope_for(length: int) -> str:
    """``direct`` when the service uses the affected version itself (path length 1)."""
    return "direct" if length == 1 else "transitive"


def path_text(path: list[dict[str, Any]]) -> str:
    return " > ".join(f"{n.get('name')}@{n.get('version') or ''}" for n in path)


def _path_key(row: dict[str, Any]) -> tuple[int, str]:
    return (row["len"], path_text(row["path"]))


def pick_one_per_service(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One row per service: minimum length, ties broken by path text; sorted by service."""
    best: dict[str, dict[str, Any]] = {}
    for row in rows:
        cur = best.get(row["service"])
        if cur is None or _path_key(row) < _path_key(cur):
            best[row["service"]] = row
    return [best[s] for s in sorted(best)]


def to_exposure_path(length: int, path: list[dict[str, Any]]) -> ExposurePath:
    return ExposurePath(
        length=length,
        nodes=[
            PathNode(
                label=n["label"], name=n["name"], version=n.get("version"),
                ecosystem=n.get("ecosystem"),
            )
            for n in path
        ],
    )


def merge_paths(
    shortest: dict[str, Any], candidates: list[dict[str, Any]], limit: int
) -> tuple[list[dict[str, Any]], bool]:
    """Extra paths for one service: ``candidates`` minus the shortest path, de-duplicated,
    ordered by (length, path text), capped at ``limit``. Returns (extras, truncated)."""
    seen = {path_text(shortest["path"])}
    extras: list[dict[str, Any]] = []
    for row in sorted(candidates, key=_path_key):
        text = path_text(row["path"])
        if text in seen:
            continue
        seen.add(text)
        extras.append(row)
    return extras[:limit], len(extras) > limit


def build_service_exposure(
    shortest: dict[str, Any],
    extras: list[dict[str, Any]] | None = None,
    truncated: bool = False,
) -> ServiceExposure:
    return ServiceExposure(
        service=shortest["service"],
        affected=AffectedVersion(
            ecosystem=shortest["eco"], name=shortest["name"], version=shortest["version"]
        ),
        scope=scope_for(shortest["len"]),  # type: ignore[arg-type]
        shortest_path=to_exposure_path(shortest["len"], shortest["path"]),
        extra_paths=[to_exposure_path(r["len"], r["path"]) for r in extras or []],
        paths_truncated=truncated,
    )


def advisory_summary(row: dict[str, Any]) -> AdvisorySummary:
    severity = row.get("severity")
    return AdvisorySummary(
        id=row["id"],
        summary=row.get("summary") or "",
        severity=severity if severity in SEVERITIES else "UNKNOWN",
        published=row.get("published"),
        modified=row.get("modified") or "",
        aliases=list(row.get("aliases") or []),
        source_file=row.get("file") or "",
        sha256=row.get("sha") or "",
        imported_at=row.get("ts") or "",
    )


def fixed_versions_map(rows: list[dict[str, Any]]) -> dict[str, list[str]]:
    return {f"{r['eco']}:{r['name']}": list(r.get("fixed") or []) for r in rows}


def build_advisory_exposure(
    advisory: dict[str, Any],
    exposed: list[ServiceExposure],
    fixed_rows: list[dict[str, Any]],
) -> AdvisoryExposureResponse:
    return AdvisoryExposureResponse(
        advisory=advisory_summary(advisory),
        exposed_services=sorted(exposed, key=lambda e: e.service),
        fixed_versions=fixed_versions_map(fixed_rows),
    )
