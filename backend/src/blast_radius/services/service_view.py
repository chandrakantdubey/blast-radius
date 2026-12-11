"""Pure ordering and shaping for the per-service exposure view (Requirement 8)."""
from typing import Any

SEVERITY_ORDER = ("CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN")
_RANK = {name: i for i, name in enumerate(SEVERITY_ORDER)}


def normalize_severity(value: Any) -> str:
    """Return a known severity name; anything else (including None) is UNKNOWN."""
    return value if isinstance(value, str) and value in _RANK else "UNKNOWN"


def severity_rank(value: Any) -> int:
    return _RANK[normalize_severity(value)]


def sort_key(row: dict[str, Any]) -> tuple[int, int, str, str, str]:
    """Severity rank, shortest path length, advisory id (Requirement 8.2).

    Affected package name and version break remaining ties so output is deterministic.
    """
    return (
        severity_rank(row.get("severity")),
        int(row["len"]),
        str(row["advisory"]),
        str(row.get("name", "")),
        str(row.get("version", "")),
    )


def order_exposures(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Sort Q-R3 rows for one service without mutating the input."""
    return sorted(rows, key=sort_key)


def scope_of(length: int) -> str:
    return "direct" if length == 1 else "transitive"
