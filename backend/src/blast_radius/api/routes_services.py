"""Service list and per-service exposure routes (Requirement 8)."""
from collections import Counter
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path

from blast_radius.api.deps import get_repo
from blast_radius.api.models import (
    SERVICE_NAME,
    AffectedVersion,
    ExposurePath,
    PathNode,
    ServiceExposureEntry,
    ServiceExposureResponse,
    ServiceInfo,
)
from blast_radius.db.repo import Repository
from blast_radius.errors import ApiError
from blast_radius.services.service_view import normalize_severity, order_exposures, scope_of

router = APIRouter()

ServiceName = Annotated[str, Path(pattern=SERVICE_NAME)]


def _entry(row: dict[str, Any]) -> ServiceExposureEntry:
    length = int(row["len"])
    return ServiceExposureEntry(
        advisory_id=row["advisory"],
        summary=row.get("summary") or "",
        severity=normalize_severity(row.get("severity")),  # type: ignore[arg-type]
        affected=AffectedVersion(ecosystem=row["eco"], name=row["name"], version=row["version"]),
        scope=scope_of(length),  # type: ignore[arg-type]
        shortest_path=ExposurePath(length=length, nodes=[PathNode(**n) for n in row["path"]]),
        fixed_versions=list(row.get("fixed") or []),
    )


@router.get("/services", response_model=list[ServiceInfo])
async def list_services(repo: Annotated[Repository, Depends(get_repo)]) -> list[ServiceInfo]:
    services = await repo.list_services()
    counts = Counter(row["service"] for row in await repo.service_exposures(None))
    return [
        ServiceInfo(
            name=s["name"],
            format=s["format"],
            ecosystem=s["eco"],
            source_file=s["file"],
            sha256=s["sha"],
            imported_at=s["ts"],
            package_version_count=s["pv_count"],
            direct_count=s["direct_count"],
            exposure_count=counts.get(s["name"], 0),
        )
        for s in services
    ]


@router.get("/services/{name}/exposures", response_model=ServiceExposureResponse)
async def service_exposures(
    name: ServiceName, repo: Annotated[Repository, Depends(get_repo)]
) -> ServiceExposureResponse:
    if await repo.get_service(name) is None:
        raise ApiError("service_not_found", 404, f"Service '{name}' does not exist")
    rows = order_exposures(await repo.service_exposures(name))
    return ServiceExposureResponse(service=name, entries=[_entry(r) for r in rows])
