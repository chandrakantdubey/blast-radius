"""Unit tests for the pure fix planner (Requirement 9)."""

from __future__ import annotations

from blast_radius.fixplan import DISCLAIMER, Atom, canonical_json, plan
from blast_radius.versions.ranges import Event, OsvRange

LODASH_RANGE = (OsvRange("SEMVER", (Event("introduced", "0"), Event("fixed", "4.17.21"))),)


def _atom(
    service: str,
    advisory: str,
    name: str = "lodash",
    version: str = "4.17.15",
    fixed: tuple[str, ...] = ("4.17.21",),
    ranges: tuple[OsvRange, ...] = LODASH_RANGE,
    via: tuple[str, ...] = ("express",),
) -> Atom:
    nodes = [("Service", service, None, None)]
    nodes += [("PackageVersion", n, "1.0.0", "npm") for n in via]
    nodes.append(("PackageVersion", name, version, "npm"))
    return Atom(
        service=service,
        advisory=advisory,
        eco="npm",
        name=name,
        version=version,
        length=len(nodes) - 1,
        path=tuple(nodes),
        fixed=fixed,
        ranges=ranges,
    )


def test_shared_transitive_package_one_step_clears_both_services() -> None:
    atoms = [_atom("svc-a", "GHSA-1"), _atom("svc-b", "GHSA-1")]
    result = plan(atoms)
    assert result["total_pairs"] == 2
    assert len(result["steps"]) == 1
    step = result["steps"][0]
    assert (step["package"], step["from_version"], step["to_version"]) == (
        "lodash",
        "4.17.15",
        "4.17.21",
    )
    assert [s["service"] for s in step["services"]] == ["svc-a", "svc-b"]
    assert {s["scope"] for s in step["services"]} == {"transitive"}
    assert step["cleared_pairs"] == 2
    assert step["remaining_pairs"] == 0
    assert result["remaining_pairs"] == 0
    assert result["unfixable"] == []
    assert result["disclaimer"] == DISCLAIMER


def test_unfixable_without_fixed_version_is_excluded_from_steps() -> None:
    atoms = [_atom("svc-a", "GHSA-1"), _atom("svc-a", "GHSA-2", name="left-pad", fixed=())]
    result = plan(atoms)
    assert [u["reason"] for u in result["unfixable"]] == ["no_fixed_version"]
    assert result["unfixable"][0]["advisory_id"] == "GHSA-2"
    assert result["remaining_pairs"] == 1
    assert [s["package"] for s in result["steps"]] == ["lodash"]


def test_no_compatible_target_when_all_fixed_versions_still_affected() -> None:
    always = (OsvRange("SEMVER", (Event("introduced", "0"),)),)
    result = plan([_atom("svc-a", "GHSA-1", ranges=always)])
    assert result["steps"] == []
    assert result["unfixable"][0]["reason"] == "no_compatible_target"
    assert result["remaining_pairs"] == 1


def test_greedy_prefers_larger_clear_then_name_tiebreak() -> None:
    atoms = [
        _atom("svc-a", "GHSA-1"),
        _atom("svc-b", "GHSA-1"),
        _atom("svc-a", "GHSA-2", name="aaa"),
    ]
    steps = plan(atoms)["steps"]
    assert [s["package"] for s in steps] == ["lodash", "aaa"]
    assert [s["remaining_pairs"] for s in steps] == [1, 0]


def test_scope_direct_for_path_length_one() -> None:
    result = plan([_atom("svc-a", "GHSA-1", via=())])
    assert result["steps"][0]["services"][0]["scope"] == "direct"


def test_canonical_json_is_order_independent_and_compact() -> None:
    atoms = [_atom("svc-b", "GHSA-1"), _atom("svc-a", "GHSA-1"), _atom("svc-a", "GHSA-2", name="x")]
    a = canonical_json(plan(atoms))
    b = canonical_json(plan(list(reversed(atoms))))
    assert a == b
    assert ", " not in a and ": " not in a


def test_repeat_plan_is_byte_identical_and_disclaimer_present_when_empty() -> None:
    atoms = [_atom("svc-a", "GHSA-1"), _atom("svc-b", "GHSA-1")]
    assert canonical_json(plan(atoms)) == canonical_json(plan(atoms))
    empty = plan([])
    assert empty["steps"] == [] and empty["disclaimer"] == DISCLAIMER
