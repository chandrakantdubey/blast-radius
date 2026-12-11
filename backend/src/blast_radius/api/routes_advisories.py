"""Advisory list, detail and exposure routes (Requirements 7.1, 7.2, 7.5, 7.6)."""
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query

from blast_radius.api.deps import get_repo
from blast_radius.api.models import AdvisoryExposureResponse, AdvisorySummary
from blast_radius.db.repo import Repository
from blast_radius.errors import ApiError
from blast_radius.services.exposure import (
    advisory_summary,
    build_advisory_exposure,
    build_service_exposure,
    merge_paths,
    pick_one_per_service,
)

router = APIRouter()

MaxDepth = Annotated[int, Query(ge=1, le=12)]
MaxPaths = Annotated[int, Query(ge=1, le=20)]
ALL_ADVISORIES = 1_000_000


def advisory_not_found(advisory_id: str) -> ApiError:
    return ApiError("advisory_not_found", 404, f"Advisory {advisory_id} was not found")


async def advisory_exposure(
    repo: Repository,
    advisory: dict[str, Any],
    *,
    paths: str,
    max_depth: int,
    max_paths: int,
    package: tuple[str, str] | None = None,
) -> AdvisoryExposureResponse:
    """Exposure of one advisory; ``package`` restricts affected versions to one Package."""
    rows = await repo.exposure_for_advisory(advisory["id"], max_depth + 1)
    if package is not None:
        rows = [r for r in rows if (r["eco"], r["name"]) == package]
    exposed = []
    for shortest in pick_one_per_service(rows):
        extras: list[dict[str, Any]] = []
        truncated = False
        if paths == "all":
            found = await repo.all_paths(
                shortest["service"], shortest["vkey"], max_depth + 1, max_paths + 2
            )
            extras, truncated = merge_paths(shortest, found, max_paths)
        exposed.append(build_service_exposure(shortest, extras, truncated))
    fixed = await repo.advisory_fixed_versions(advisory["id"])
    return build_advisory_exposure(advisory, exposed, fixed)


@router.get("/advisories", response_model=list[AdvisorySummary])
async def list_advisories(
    repo: Annotated[Repository, Depends(get_repo)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    exposed_only: bool = False,
) -> list[AdvisorySummary]:
    if not exposed_only:
        return [advisory_summary(r) for r in await repo.list_advisories(limit, offset)]
    exposed_ids = {r["advisory"] for r in await repo.service_exposures(None)}
    rows = [r for r in await repo.list_advisories(ALL_ADVISORIES, 0) if r["id"] in exposed_ids]
    return [advisory_summary(r) for r in rows[offset : offset + limit]]


@router.get("/advisories/{advisory_id}", response_model=AdvisorySummary)
async def get_advisory(
    advisory_id: str, repo: Annotated[Repository, Depends(get_repo)]
) -> AdvisorySummary:
    row = await repo.get_advisory(advisory_id)
    if row is None:
        raise advisory_not_found(advisory_id)
    return advisory_summary(row)


@router.get("/advisories/{advisory_id}/exposure", response_model=AdvisoryExposureResponse)
async def get_advisory_exposure(
    advisory_id: str,
    repo: Annotated[Repository, Depends(get_repo)],
    paths: Literal["shortest", "all"] = "shortest",
    max_depth: MaxDepth = 8,
    max_paths_per_service: MaxPaths = 5,
) -> AdvisoryExposureResponse:
    row = await repo.get_advisory(advisory_id)
    if row is None:
        raise advisory_not_found(advisory_id)
    return await advisory_exposure(
        repo, row, paths=paths, max_depth=max_depth, max_paths=max_paths_per_service
    )
