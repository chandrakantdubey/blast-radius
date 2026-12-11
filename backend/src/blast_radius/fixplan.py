"""Pure greedy fix planner (Requirement 9). No database imports, no I/O.

Plans bumps of the affected PackageVersion itself. Targets come from
``lowest_fixed_outside``; the greedy loop picks the bump that clears the most
(service, advisory) pairs. See design.md, "Fix planner".
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from blast_radius.ingest.matcher import ranges_from_json
from blast_radius.versions.ranges import AdvisoryRule, OsvRange, lowest_fixed_outside

DISCLAIMER = (
    "This plan does not verify that the target version is compatible with the version "
    "ranges the service declares. It is a greedy plan and is not provably minimal. It "
    "covers only the advisories in the OSV snapshot loaded into the Store."
)

REASON_NO_FIXED = "no_fixed_version"
REASON_NO_TARGET = "no_compatible_target"

Pair = tuple[str, str]  # (service, advisory id)
AtomId = tuple[str, str, str]  # (service, advisory id, affected key)
VKey = tuple[str, str, str]  # (ecosystem, name, version)


@dataclass(frozen=True)
class Atom:
    """One (service, advisory, affected PackageVersion) exposure with its shortest path."""

    service: str
    advisory: str
    eco: str
    name: str
    version: str
    length: int
    path: tuple[tuple[str, str, str | None, str | None], ...]  # label, name, version, ecosystem
    fixed: tuple[str, ...] = ()
    ranges: tuple[OsvRange, ...] = ()
    versions: tuple[str, ...] = ()

    @property
    def vkey(self) -> VKey:
        return (self.eco, self.name, self.version)

    @property
    def pair(self) -> Pair:
        return (self.service, self.advisory)

    @property
    def atom_id(self) -> AtomId:
        return (self.service, self.advisory, "\x1f".join(self.vkey))

    @property
    def scope(self) -> str:
        return "direct" if self.length == 1 else "transitive"

    def path_sort_key(self) -> tuple[int, tuple[Any, ...]]:
        return (self.length, tuple(tuple(n or "" for n in node) for node in self.path))


def atoms_from_rows(rows: Iterable[Mapping[str, Any]]) -> list[Atom]:
    """Build atoms from Q-R3 rows (``Repository.service_exposures``)."""
    out: list[Atom] = []
    for r in rows:
        ranges = r.get("ranges")
        out.append(
            Atom(
                service=r["service"],
                advisory=r["advisory"],
                eco=r["eco"],
                name=r["name"],
                version=r["version"],
                length=int(r["len"]),
                path=tuple(
                    (n["label"], n["name"], n.get("version"), n.get("ecosystem")) for n in r["path"]
                ),
                fixed=tuple(r.get("fixed") or ()),
                ranges=tuple(ranges)
                if isinstance(ranges, (list, tuple))
                else ranges_from_json(ranges),
                versions=tuple(r.get("versions") or ()),
            )
        )
    return out


def _path_dict(atom: Atom) -> dict[str, Any]:
    return {
        "length": atom.length,
        "nodes": [
            {"label": lab, "name": nm, "version": ver, "ecosystem": eco}
            for lab, nm, ver, eco in atom.path
        ],
    }


def _dedupe(atoms: Iterable[Atom]) -> list[Atom]:
    """One atom per (service, advisory, affected version); the shortest path wins."""
    best: dict[AtomId, Atom] = {}
    for a in atoms:
        cur = best.get(a.atom_id)
        if cur is None or a.path_sort_key() < cur.path_sort_key():
            best[a.atom_id] = a
    return [best[k] for k in sorted(best)]


def plan(atoms: Iterable[Atom], scope: str = "all") -> dict[str, Any]:
    """Compute the greedy fix plan as a JSON-ready dict with sorted, total orderings."""
    all_atoms = _dedupe(atoms)
    pairs: dict[Pair, list[Atom]] = defaultdict(list)
    by_key: dict[VKey, list[Atom]] = defaultdict(list)
    for a in all_atoms:
        pairs[a.pair].append(a)
        by_key[a.vkey].append(a)

    # Target per affected version (design step 2).
    targets: dict[VKey, str] = {}
    atom_reason: dict[AtomId, str] = {}
    for vkey, key_atoms in by_key.items():
        eco, _name, version = vkey
        fixable: dict[str, Atom] = {}  # advisory -> atom, those with a non-empty fixed list
        for a in key_atoms:
            if a.fixed:
                fixable.setdefault(a.advisory, a)
        for a in key_atoms:
            if a.advisory not in fixable:
                atom_reason[a.atom_id] = REASON_NO_FIXED
        if not fixable:
            continue
        candidates = sorted({v for a in fixable.values() for v in a.fixed})
        rules = [AdvisoryRule(ranges=a.ranges, versions=a.versions) for a in fixable.values()]
        target = lowest_fixed_outside(eco, version, candidates, rules)  # type: ignore[arg-type]
        if target is None:
            for a in key_atoms:
                if a.advisory in fixable:
                    atom_reason[a.atom_id] = REASON_NO_TARGET
        else:
            targets[vkey] = target

    # Universe: pairs whose atoms all have a target and are not unfixable.
    unfixable_pairs = {p for p, ats in pairs.items() if any(a.atom_id in atom_reason for a in ats)}
    clearable = {p: ats for p, ats in pairs.items() if p not in unfixable_pairs}

    remaining_atoms: dict[Pair, set[AtomId]] = {
        p: {a.atom_id for a in ats} for p, ats in clearable.items()
    }
    atom_by_id = {a.atom_id: a for a in all_atoms}
    cand_atoms: dict[VKey, set[AtomId]] = defaultdict(set)
    for ats in clearable.values():
        for a in ats:
            cand_atoms[a.vkey].add(a.atom_id)
    candidates_left = {k for k in cand_atoms if k in targets}

    total_pairs = len(pairs)
    remaining = len(clearable)
    steps: list[dict[str, Any]] = []
    while remaining > 0:
        best: tuple[tuple[int, int], VKey] | None = None
        for vkey in candidates_left:
            covered_ids = [
                i for i in cand_atoms[vkey] if _is_remaining(i, atom_by_id, remaining_atoms)
            ]
            if not covered_ids:
                continue
            per_pair: dict[Pair, int] = defaultdict(int)
            for i in covered_ids:
                per_pair[atom_by_id[i].pair] += 1
            cleared = sum(1 for p, n in per_pair.items() if n == len(remaining_atoms[p]))
            score = (cleared, len(covered_ids))
            if best is None or score > best[0] or (score == best[0] and _tie(vkey) < _tie(best[1])):
                best = (score, vkey)
        if best is None:  # defensive: every clearable pair has a candidate
            break
        vkey = best[1]
        covered = sorted(
            (
                atom_by_id[i]
                for i in cand_atoms[vkey]
                if _is_remaining(i, atom_by_id, remaining_atoms)
            ),
            key=lambda a: a.atom_id,
        )
        cleared_pairs: set[Pair] = set()
        for a in covered:
            remaining_atoms[a.pair].discard(a.atom_id)
        for p in {a.pair for a in covered}:
            if not remaining_atoms[p]:
                cleared_pairs.add(p)
        remaining -= len(cleared_pairs)
        candidates_left.discard(vkey)

        per_service: dict[str, Atom] = {}
        for a in covered:
            cur = per_service.get(a.service)
            if cur is None or a.path_sort_key() < cur.path_sort_key():
                per_service[a.service] = a
        eco, name, version = vkey
        steps.append(
            {
                "rank": len(steps) + 1,
                "ecosystem": eco,
                "package": name,
                "from_version": version,
                "to_version": targets[vkey],
                "services": [
                    {
                        "service": svc,
                        "scope": per_service[svc].scope,
                        "removed_path": _path_dict(per_service[svc]),
                    }
                    for svc in sorted(per_service)
                ],
                "advisories_cleared": sorted({adv for _svc, adv in cleared_pairs}),
                "cleared_pairs": len(cleared_pairs),
                "remaining_pairs": remaining + len(unfixable_pairs),
            }
        )

    unfixable = [
        {
            "service": a.service,
            "advisory_id": a.advisory,
            "affected": {"ecosystem": a.eco, "name": a.name, "version": a.version},
            "reason": atom_reason[a.atom_id],
        }
        for a in all_atoms
        if a.atom_id in atom_reason
    ]
    unfixable.sort(
        key=lambda u: (
            u["service"],
            u["advisory_id"],
            u["affected"]["ecosystem"],
            u["affected"]["name"],
            u["affected"]["version"],
        )
    )
    return {
        "scope": scope,
        "total_pairs": total_pairs,
        "steps": steps,
        "unfixable": unfixable,
        "remaining_pairs": total_pairs - sum(s["cleared_pairs"] for s in steps),
        "disclaimer": DISCLAIMER,
    }


def _is_remaining(
    atom_id: AtomId, atom_by_id: Mapping[AtomId, Atom], remaining: Mapping[Pair, set[AtomId]]
) -> bool:
    return atom_id in remaining[atom_by_id[atom_id].pair]


def _tie(vkey: VKey) -> tuple[str, str, str]:
    eco, name, version = vkey
    return (name, eco, version)


def canonical_json(plan_dict: Mapping[str, Any]) -> str:
    """Byte-stable JSON: sorted keys, compact separators, no timestamp (Requirement 9.7)."""
    return json.dumps(plan_dict, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def plan_for_rows(rows: Sequence[Mapping[str, Any]], scope: str = "all") -> dict[str, Any]:
    return plan(atoms_from_rows(rows), scope)
