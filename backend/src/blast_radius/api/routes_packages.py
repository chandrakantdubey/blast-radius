"""Package exposure route; scoped npm names contain ``/`` (Requirement 7.3)."""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends

from blast_radius.api.deps import get_repo
from blast_radius.api.models import PackageExposureResponse
from blast_radius.api.routes_advisories import MaxDepth, MaxPaths, advisory_exposure
from blast_radius.db.repo import Repository
from blast_radius.errors import ApiError

router = APIRouter()


@router.get("/packages/{ecosystem}/{name:path}/exposure", response_model=PackageExposureResponse)
async def get_package_exposure(
    ecosystem: str,
    name: str,
    repo: Annotated[Repository, Depends(get_repo)],
    paths: Literal["shortest", "all"] = "shortest",
    max_depth: MaxDepth = 8,
    max_paths_per_service: MaxPaths = 5,
) -> PackageExposureResponse:
    if not await repo.package_exists(ecosystem, name):
        raise ApiError("package_not_found", 404, f"Package {ecosystem}:{name} was not found")
    advisories = []
    for advisory_id in await repo.advisories_for_package(ecosystem, name):
        row = await repo.get_advisory(advisory_id)
        if row is None:
            continue
        advisories.append(
            await advisory_exposure(
                repo, row, paths=paths, max_depth=max_depth, max_paths=max_paths_per_service,
                package=(ecosystem, name),
            )
        )
    return PackageExposureResponse(
        package={"ecosystem": ecosystem, "name": name}, advisories=advisories
    )
