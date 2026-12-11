# ruff: noqa: E501
"""Property-based tests on pure code: Properties 1, 7, 13, 14, 15, 27, 28."""
import json
from collections import defaultdict
from functools import cmp_to_key

from hypothesis import given
from hypothesis import strategies as st
from packaging.version import Version

from blast_radius.fixplan import Atom, plan
from blast_radius.ingest.npm_lock import parse_package_lock
from blast_radius.services.overlap import compare, shared_exposure
from blast_radius.services.service_view import order_exposures, severity_rank
from blast_radius.versions import semver
from blast_radius.versions.ranges import Event, OsvRange, Verdict, evaluate

# --- Property 1: npm lockfile parsing is faithful -----------------------------------------

NAMES = ["a", "b", "c", "d", "@s/e"]


@st.composite
def _npm_lock(draw: st.DrawFn) -> dict:
    top = {n: f"1.{draw(st.integers(0, 3))}.0" for n in NAMES}
    packages: dict[str, dict] = {}
    for n in NAMES:
        packages[f"node_modules/{n}"] = {"version": top[n]}
    # nested copies at other versions under some top-level packages
    for parent in draw(st.lists(st.sampled_from(NAMES), unique=True, max_size=3)):
        child = draw(st.sampled_from([x for x in NAMES if x != parent]))
        packages[f"node_modules/{parent}/node_modules/{child}"] = {"version": f"2.{draw(st.integers(0, 3))}.0"}
    for path, entry in packages.items():
        own = path.rsplit("node_modules/", 1)[1]
        deps = draw(st.lists(st.sampled_from([x for x in NAMES if x != own]), unique=True, max_size=3))
        if deps:
            entry["dependencies"] = {d: "*" for d in deps}
    root_deps = draw(st.lists(st.sampled_from(NAMES), unique=True, min_size=1, max_size=4))
    packages[""] = {"name": "root", "version": "0.0.0", "dependencies": {d: "*" for d in root_deps}}
    return {"name": "root", "lockfileVersion": draw(st.sampled_from([2, 3])), "packages": packages}


def _resolve(packages: dict, path: str, dep: str) -> str:
    """Node resolution: nearest node_modules/<dep> walking up from ``path``."""
    base = path
    while True:
        candidate = f"{base}/node_modules/{dep}" if base else f"node_modules/{dep}"
        if candidate in packages:
            return candidate
        if not base:
            raise AssertionError("unresolvable in generator")
        base = base.rsplit("/node_modules/", 1)[0] if "/node_modules/" in base else ""


def _nv(packages: dict, path: str) -> tuple[str, str]:
    return path.rsplit("node_modules/", 1)[1], packages[path]["version"]


# Feature: core-product, Property 1: npm lockfile parsing is faithful
@given(_npm_lock())
def test_npm_parse_matches_node_resolution(doc: dict) -> None:
    pk = doc["packages"]
    parsed = parse_package_lock(json.dumps(doc).encode())
    assert {(p.name, p.version) for p in parsed.packages} == {_nv(pk, p) for p in pk if p}
    want_edges = set()
    for path, entry in pk.items():
        if not path:
            continue
        for dep in entry.get("dependencies", {}):
            src, dst = _nv(pk, path), _nv(pk, _resolve(pk, path, dep))
            if src != dst:
                want_edges.add((*src, *dst))
    assert {(e.from_name, e.from_version, e.to_name, e.to_version) for e in parsed.edges} == want_edges
    want_direct = {_nv(pk, f"node_modules/{d}") for d in pk[""]["dependencies"]}
    assert {(d.name, d.version) for d in parsed.direct} == want_direct
    assert all(e.from_name != "root" for e in parsed.edges)


# --- Property 7: PEP 440 evaluation agrees with packaging ---------------------------------

_pep440 = st.builds(
    lambda epoch, rel, pre, post, dev, local: (f"{epoch}!" if epoch else "")
    + ".".join(map(str, rel))
    + (pre or "")
    + (f".post{post}" if post is not None else "")
    + (f".dev{dev}" if dev is not None else "")
    + (f"+{local}" if local else ""),
    st.sampled_from([0, 0, 0, 1]),
    st.lists(st.integers(0, 3), min_size=1, max_size=3),
    st.one_of(st.none(), st.builds(lambda k, n: f"{k}{n}", st.sampled_from(["a", "b", "rc"]), st.integers(0, 2))),
    st.one_of(st.none(), st.integers(0, 2)),
    st.one_of(st.none(), st.integers(0, 2)),
    st.one_of(st.none(), st.sampled_from(["ubuntu", "1"])),
)


# Feature: core-product, Property 7: PEP 440 range evaluation agrees with an independent oracle
@given(_pep440, _pep440, _pep440, st.sampled_from(["fixed", "last_affected"]))
def test_pep440_single_range_matches_packaging(v: str, x: str, y: str, end: str) -> None:
    lo, hi = sorted([x, y], key=Version)
    rng = OsvRange("ECOSYSTEM", (Event("introduced", lo), Event(end, hi)))  # type: ignore[arg-type]
    vv = Version(v)
    inside = vv >= Version(lo) and (vv < Version(hi) if end == "fixed" else vv <= Version(hi))
    verdict, _ = evaluate("PyPI", v, (rng,), ())
    assert (verdict is Verdict.AFFECTED) == inside


@given(st.from_regex(r"[a-z]{2,5}|1\.0\.0\.\.|==1", fullmatch=True))
def test_invalid_pep440_is_never_affected(v: str) -> None:
    verdict, _ = evaluate("PyPI", v, (OsvRange("ECOSYSTEM", (Event("introduced", "0"),)),), ())
    assert verdict is not Verdict.AFFECTED


# --- Property 13: service view ordering ---------------------------------------------------


# Feature: core-product, Property 13: Service view ordering
@given(
    st.lists(
        st.fixed_dictionaries(
            {
                "severity": st.sampled_from(["CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN", None, "weird"]),
                "len": st.integers(1, 6),
                "advisory": st.sampled_from(["A-1", "A-2", "B-1", "C-9"]),
                "name": st.sampled_from(["x", "y"]),
                "version": st.sampled_from(["1", "2"]),
            }
        ),
        max_size=25,
    )
)
def test_service_view_order(rows: list[dict]) -> None:
    out = order_exposures(rows)
    keys = [(severity_rank(r["severity"]), r["len"], r["advisory"]) for r in out]
    assert keys == sorted(keys)
    assert sorted(map(id, out)) == sorted(map(id, rows))


# --- Properties 14 and 15: greedy choice and target version -------------------------------


@st.composite
def _atoms(draw: st.DrawFn) -> list[Atom]:
    atoms = []
    for _ in range(draw(st.integers(1, 14))):
        service = draw(st.sampled_from(["s1", "s2", "s3"]))
        pkg = draw(st.sampled_from(["p", "q"]))
        installed = draw(st.integers(0, 3))
        adv = draw(st.sampled_from(["A", "B", "C", "D"]))
        # one advisory may list several fixed versions; some are below the installed version
        fixed = tuple(sorted({f"1.0.{k}" for k in draw(st.lists(st.integers(0, 7), max_size=3))}))
        events = [Event("introduced", "0")]
        if fixed:
            events.append(Event("fixed", f"1.0.{max(installed + 1, draw(st.integers(1, 7)))}"))
        atoms.append(
            Atom(
                service=service, advisory=f"{adv}-{pkg}", eco="npm", name=pkg, version=f"1.0.{installed}",
                length=draw(st.integers(1, 3)),
                path=(("Service", service, None, "npm"), ("PackageVersion", pkg, f"1.0.{installed}", "npm")),
                fixed=fixed, ranges=(OsvRange("SEMVER", tuple(events)),),
            )
        )  # fmt: skip
    # one advisory record is the same for every installed version: unify ranges/fixed per advisory
    first: dict[str, Atom] = {}
    for a in atoms:
        first.setdefault(a.advisory, a)
    return [
        Atom(a.service, a.advisory, a.eco, a.name, a.version, a.length, a.path, first[a.advisory].fixed, first[a.advisory].ranges)
        for a in atoms
    ]


# Feature: core-product, Property 14: Greedy choice is maximal with deterministic tie-break
@given(_atoms())
def test_greedy_choice_is_maximal(atoms: list[Atom]) -> None:
    p = plan(atoms)
    unfixable = {(u["service"], u["advisory_id"]) for u in p["unfixable"]}
    atoms = list({a.atom_id: a for a in atoms}.values())
    remaining: dict[tuple, set] = defaultdict(set)
    by_vkey: dict[tuple, set] = defaultdict(set)
    for a in atoms:
        if a.pair not in unfixable:
            remaining[a.pair].add(a.atom_id)
            by_vkey[a.vkey].add(a.atom_id)
    pair_of = {a.atom_id: a.pair for a in atoms}

    def score(vkey: tuple) -> tuple[int, int]:
        covered = [i for i in by_vkey[vkey] if i in remaining[pair_of[i]]]
        per_pair: dict[tuple, int] = defaultdict(int)
        for i in covered:
            per_pair[pair_of[i]] += 1
        return sum(1 for pr, n in per_pair.items() if n == len(remaining[pr])), len(covered)

    left = set(by_vkey)
    for step in p["steps"]:
        chosen = (step["ecosystem"], step["package"], step["from_version"])
        scores = {k: score(k) for k in left if score(k)[1] > 0}
        best = max(scores.values())
        assert scores[chosen] == best
        tied = [k for k, s in scores.items() if s == best]
        assert min(tied, key=lambda k: (k[1], k[0], k[2])) == chosen
        assert step["cleared_pairs"] == best[0]
        for i in by_vkey[chosen]:
            remaining[pair_of[i]].discard(i)
        left.discard(chosen)


# Feature: core-product, Property 15: Target version is the lowest fixed version outside every claimed range
@given(_atoms())
def test_target_is_lowest_fixed_outside(atoms: list[Atom]) -> None:
    p = plan(atoms)
    for step in p["steps"]:
        at_v = [a for a in atoms if a.vkey == (step["ecosystem"], step["package"], step["from_version"]) and a.fixed]
        candidates = sorted({v for a in at_v for v in a.fixed}, key=cmp_to_key(semver.compare))
        ok = [
            c
            for c in candidates
            if semver.compare(c, step["from_version"]) > 0
            and all(evaluate("npm", c, a.ranges, ())[0] is Verdict.NOT_AFFECTED for a in at_v)
        ]
        assert ok and step["to_version"] == ok[0]


# --- Properties 27 and 28: shared exposure and comparison ---------------------------------


@st.composite
def _rows(draw: st.DrawFn) -> list[dict]:
    rows = []
    for _ in range(draw(st.integers(0, 20))):
        v = draw(st.sampled_from(["1", "2"]))
        rows.append(
            {
                "service": draw(st.sampled_from(["s1", "s2", "s3", "s4"])),
                "advisory": draw(st.sampled_from(["A", "B", "C", "D", "E"])),
                "vkey": f"npm:p@{v}", "eco": "npm", "name": "p", "version": v,
                "len": draw(st.integers(1, 4)), "severity": "LOW", "summary": "",
            }
        )  # fmt: skip
    return rows


# Feature: core-product, Property 27: Shared exposure ordering and filter (P1)
@given(_rows(), st.integers(1, 5))
def test_shared_exposure_filter_and_order(rows: list[dict], n: int) -> None:
    services: dict[str, set] = defaultdict(set)
    for r in rows:
        services[r["advisory"]].add(r["service"])
    out = shared_exposure(rows, n)
    assert {e["advisory_id"] for e in out} == {a for a, s in services.items() if len(s) >= n}
    assert [(-e["service_count"], e["advisory_id"]) for e in out] == sorted((-len(services[e["advisory_id"]]), e["advisory_id"]) for e in out)
    assert all(e["service_count"] == len(services[e["advisory_id"]]) for e in out)


_set = st.sets(st.sampled_from([f"v{i}" for i in range(12)]), max_size=10)


def _info(keys: set[str]) -> dict[str, dict[str, str]]:
    return {k: {"ecosystem": "npm", "name": k, "version": "1"} for k in keys}


# Feature: core-product, Property 28: Comparison partitions the union and Jaccard is well defined (P2)
@given(_set, _set)
def test_comparison_partitions_union(a: set[str], b: set[str]) -> None:
    r = compare(_info(a), _info(b))
    shared, oa, ob = ({x["name"] for x in r[k]} for k in ("shared", "only_a", "only_b"))
    assert not (shared & oa) and not (shared & ob) and not (oa & ob)
    assert shared | oa | ob == a | b
    assert 0.0 <= r["jaccard"] <= 1.0
    assert r["jaccard"] == compare(_info(b), _info(a))["jaccard"]
    assert r["jaccard"] == round(r["jaccard"], 3)
    if a and a == b:
        assert r["jaccard"] == 1.0
