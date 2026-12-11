"""Ordering of the service view (Requirement 8.2)."""
from blast_radius.services.service_view import order_exposures, scope_of


def _row(adv: str, sev: str | None, length: int) -> dict:
    return {"advisory": adv, "severity": sev, "len": length, "name": "p", "version": "1"}


def test_orders_by_severity_then_length_then_id() -> None:
    rows = [
        _row("B", "LOW", 1),
        _row("Z", "CRITICAL", 3),
        _row("A", "CRITICAL", 3),
        _row("M", "CRITICAL", 2),
        _row("N", None, 1),
        _row("H", "HIGH", 5),
    ]
    assert [r["advisory"] for r in order_exposures(rows)] == ["M", "A", "Z", "H", "B", "N"]


def test_scope_of() -> None:
    assert scope_of(1) == "direct"
    assert scope_of(2) == "transitive"
