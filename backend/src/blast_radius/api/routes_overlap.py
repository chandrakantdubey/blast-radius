"""Shared exposure (Requirement 10) and service comparison (Requirement 12) routes."""
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from blast_radius.api.deps import get_repo
from blast_radius.api.models import SERVICE_NAME, AffectedVersion, Severity
from blast_radius.db.repo import Repository
from blast_radius.errors import ApiError
from blast_radius.services.overlap import compare, reachable_versions, shared_exposure

router = APIRouter()


class SharedService(BaseModel):
    service: str
    path_length: int
    package: AffectedVersion


class SharedExposureEntry(BaseModel):
    advisory_id: str
    summary: str
    severity: Severity
    service_count: int
    services: list[SharedService]


class SharedExposureResponse(BaseModel):
    min_services: int
    entries: list[SharedExposureEntry]


class ComparisonResponse(BaseModel):
    a: str
    b: str
    jaccard: float
    shared: list[AffectedVersion]
    only_a: list[AffectedVersion]
    only_b: list[AffectedVersion]


@router.get("/shared-exposure", response_model=SharedExposureResponse)
async def get_shared_exposure(
    repo: Annotated[Repository, Depends(get_repo)],
    min_services: Annotated[int, Query(ge=1, le=1000)] = 2,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> SharedExposureResponse:
    entries = shared_exposure(await repo.service_exposures(None), min_services)[:limit]
    return SharedExposureResponse(min_services=min_services, entries=entries)  # type: ignore[arg-type]


@router.get("/compare", response_model=ComparisonResponse)
async def compare_services(
    repo: Annotated[Repository, Depends(get_repo)],
    a: Annotated[str, Query(pattern=SERVICE_NAME)],
    b: Annotated[str, Query(pattern=SERVICE_NAME)],
) -> ComparisonResponse:
    if a == b:
        raise ApiError("validation_error", 422, "compare two different services")
    for name in (a, b):
        if await repo.get_service(name) is None:
            raise ApiError("service_not_found", 404, f"Service '{name}' does not exist")
    result = compare(
        reachable_versions(await repo.service_edges(a)),
        reachable_versions(await repo.service_edges(b)),
    )
    return ComparisonResponse(a=a, b=b, **result)  # type: ignore[arg-type]
