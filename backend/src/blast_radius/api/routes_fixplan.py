"""Fix plan route (Requirements 9.1, 9.7, 9.8)."""
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from blast_radius.api.deps import get_repo
from blast_radius.api.models import SERVICE_NAME, FixPlanResponse
from blast_radius.db.repo import Repository
from blast_radius.errors import ApiError
from blast_radius.fixplan import atoms_from_rows, canonical_json, plan

router = APIRouter()


@router.get("/fix-plan", response_model=FixPlanResponse)
async def fix_plan(
    repo: Annotated[Repository, Depends(get_repo)],
    service: Annotated[str | None, Query(pattern=SERVICE_NAME)] = None,
    max_depth: Annotated[int, Query(ge=1, le=12)] = 8,
) -> Response:
    """Greedy plan over all services, or over one service when ``service`` is given.

    The body is the planner's canonical JSON, so identical stores give identical bytes.
    """
    if service is not None and await repo.get_service(service) is None:
        raise ApiError("service_not_found", 404, f"Service '{service}' does not exist")
    rows = [r for r in await repo.service_exposures(service) if int(r["len"]) <= max_depth + 1]
    result = plan(atoms_from_rows(rows), scope=service or "all")
    FixPlanResponse.model_validate(result)
    return Response(content=canonical_json(result), media_type="application/json")
