"""Advisory-to-version matching. Pure: no database, no I/O (Requirements 4.3, 4.6, 4.8)."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from blast_radius.versions.ranges import (
    AdvisoryRule,
    Ecosystem,
    Event,
    OsvRange,
    Verdict,
    evaluate,
)


def ranges_to_json(ranges: Iterable[OsvRange]) -> str:
    """Serialize normalized ranges to the JSON text stored on ``AFFECTS.ranges``."""
    return json.dumps(
        [
            {"type": r.type, "events": [{"kind": e.kind, "version": e.version} for e in r.events]}
            for r in ranges
        ],
        sort_keys=True,
        separators=(",", ":"),
    )


def ranges_from_json(text: str | None) -> tuple[OsvRange, ...]:
    """Parse the text written by ``ranges_to_json``. ``None`` or empty text means no ranges."""
    if not text:
        return ()
    raw: list[dict[str, Any]] = json.loads(text)
    return tuple(
        OsvRange(
            type=r["type"],
            events=tuple(Event(kind=e["kind"], version=e["version"]) for e in r["events"]),
        )
        for r in raw
    )


@dataclass(frozen=True)
class MatchOutcome:
    """Versions placed inside the rule, and versions that could not be evaluated."""

    matched: tuple[str, ...]
    unmatched: tuple[tuple[str, str], ...]  # (version, reason)


def match_versions(eco: Ecosystem, rule: AdvisoryRule, versions: Iterable[str]) -> MatchOutcome:
    """Evaluate each installed version against one advisory rule.

    Unparseable versions are reported with a reason and never matched (Requirement 4.8).
    Output order follows the sorted, de-duplicated input so results are deterministic.
    """
    matched: list[str] = []
    unmatched: list[tuple[str, str]] = []
    for version in sorted(set(versions)):
        verdict, reason = evaluate(eco, version, rule.ranges, rule.versions)
        if verdict is Verdict.AFFECTED:
            matched.append(version)
        elif verdict is Verdict.UNMATCHED:
            unmatched.append((version, reason or "unparseable version"))
    return MatchOutcome(matched=tuple(matched), unmatched=tuple(unmatched))
