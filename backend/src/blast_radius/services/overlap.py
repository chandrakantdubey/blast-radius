"""Shared exposure (Requirement 10) and service comparison (Requirement 12). Pure functions."""
from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from blast_radius.services.service_view import normalize_severity


def shared_exposure(rows: Iterable[dict[str, Any]], min_services: int) -> list[dict[str, Any]]:
    """Group Q-R3 rows by advisory; keep advisories exposing at least ``min_services`` services.

    Ordered by the number of exposed services descending, then advisory id ascending. Each service
    is listed once, with the affected version reached by its shortest path.
    """
    by_adv: dict[str, dict[str, Any]] = {}
    for r in rows:
        entry = by_adv.setdefault(
            r["advisory"],
            {
                "advisory_id": r["advisory"],
                "summary": r.get("summary") or "",
                "severity": normalize_severity(r.get("severity")),
                "services": {},
            },
        )
        current = entry["services"].get(r["service"])
        if current is None or (int(r["len"]), r["vkey"]) < (current["path_length"], current["key"]):
            entry["services"][r["service"]] = {
                "service": r["service"],
                "key": r["vkey"],
                "path_length": int(r["len"]),
                "package": {"ecosystem": r["eco"], "name": r["name"], "version": r["version"]},
            }
    out = []
    for entry in by_adv.values():
        services = [
            {k: v for k, v in s.items() if k != "key"}
            for _, s in sorted(entry["services"].items())
        ]
        if len(services) >= min_services:
            out.append({**entry, "service_count": len(services), "services": services})
    out.sort(key=lambda e: (-e["service_count"], e["advisory_id"]))
    return out


def reachable_versions(edges: Iterable[dict[str, Any]]) -> dict[str, dict[str, str]]:
    """PackageVersions reachable from the Service along its own edges (cycle-safe BFS).

    ``edges`` are Q-R7 rows; rows whose source label is ``Service`` are the starting points.
    """
    info: dict[str, dict[str, str]] = {}
    adj: dict[str, set[str]] = defaultdict(set)
    frontier: list[str] = []
    for e in edges:
        info[e["dst"]] = {"ecosystem": e["eco"], "name": e["name"], "version": e["version"]}
        if e["src_label"] == "Service":
            frontier.append(e["dst"])
        else:
            adj[e["src"]].add(e["dst"])
    seen: set[str] = set()
    while frontier:
        key = frontier.pop()
        if key in seen:
            continue
        seen.add(key)
        frontier.extend(adj[key] - seen)
    return {k: info[k] for k in sorted(seen)}


def compare(a: dict[str, dict[str, str]], b: dict[str, dict[str, str]]) -> dict[str, Any]:
    shared = sorted(a.keys() & b.keys())
    only_a = sorted(a.keys() - b.keys())
    only_b = sorted(b.keys() - a.keys())
    union = len(a.keys() | b.keys())
    return {
        "shared": [a[k] for k in shared],
        "only_a": [a[k] for k in only_a],
        "only_b": [b[k] for k in only_b],
        "jaccard": round(len(shared) / union, 3) if union else 0.0,
    }
