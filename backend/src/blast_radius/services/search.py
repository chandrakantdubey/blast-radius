"""Full-text query sanitizer and result shaping (Requirements 11.1 to 11.5)."""
import re
from collections.abc import Iterable
from typing import Any

from blast_radius.errors import ApiError

_TOKEN = re.compile(r"[A-Za-z0-9._@/-]+")


def sanitize_query(q: str) -> str:
    """Reduce ``q`` to safe tokens joined by spaces; 422 when no token remains."""
    tokens = _TOKEN.findall(q)
    if not tokens:
        raise ApiError(
            "validation_error",
            422,
            "The request is invalid",
            [{"field": "q", "message": "query has no searchable characters"}],
        )
    return " ".join(tokens)


def shape_hits(rows: Iterable[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Convert repository rows to API hits ordered by score descending, then id."""
    hits: list[dict[str, Any]] = []
    for r in rows:
        hit: dict[str, Any] = {"type": r["kind"], "id": r["id"], "score": float(r["score"])}
        if r["kind"] == "advisory":
            hit["summary"] = r.get("summary")
        else:
            hit["name"] = r.get("name")
            hit["ecosystem"] = r.get("eco")
        hits.append(hit)
    hits.sort(key=lambda h: (-h["score"], h["id"]))
    return hits[:limit]
