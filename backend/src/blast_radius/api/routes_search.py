"""GET /api/search (Requirement 11)."""
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from blast_radius.api.deps import get_repo
from blast_radius.api.models import SearchResponse
from blast_radius.db.repo import Repository
from blast_radius.services.search import sanitize_query, shape_hits

router = APIRouter()


@router.get("/search", response_model=SearchResponse)
async def search(
    repo: Annotated[Repository, Depends(get_repo)],
    q: Annotated[str, Query(min_length=2, max_length=200)],
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> SearchResponse:
    text = sanitize_query(q)
    rows = await repo.search(text, limit)
    return SearchResponse.model_validate({"query": q, "hits": shape_hits(rows, limit)})
