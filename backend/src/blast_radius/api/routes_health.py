"""Liveness and store statistics."""
from importlib import metadata
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends

import blast_radius
from blast_radius.api.deps import get_repo, get_settings
from blast_radius.api.models import HealthResponse, StatsResponse
from blast_radius.config import Settings
from blast_radius.db.repo import Repository

router = APIRouter()


def _relate_version() -> str:
    try:
        return metadata.version("relate-db")
    except metadata.PackageNotFoundError:
        return "unknown"


@router.get("/health", response_model=HealthResponse)
async def health(settings: Annotated[Settings, Depends(get_settings)]) -> HealthResponse:
    return HealthResponse(
        status="ok",
        version=blast_radius.__version__,
        relate_version=_relate_version(),
        store=Path(settings.store_path).name,
        read_only=settings.read_only,
    )


@router.get("/stats", response_model=StatsResponse)
async def stats(repo: Annotated[Repository, Depends(get_repo)]) -> StatsResponse:
    counts = await repo.counts()
    return StatsResponse(
        nodes=counts.nodes,
        relationships=counts.relationships,
        total_nodes=counts.total_nodes,
        total_relationships=counts.total_relationships,
    )
